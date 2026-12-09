"""Write a bounded-memory XLSX from the same scoped comparison and report rows."""

from datetime import datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from xlsxwriter import Workbook

from app.services.wechat_shop_live_compare import comparison_batch, comparison_query
from app.services.wechat_shop_live_products import product_datasets, product_sessions
from app.services.wechat_shop_snapshots import REFUND_SUCCESSES
from app.services.wechat_time import SHANGHAI

BATCH_SIZE = 30
XLSX_ROWS = 1_048_576
LIVE_STATUS = {"draft": "草稿", "scheduled": "已发布预告", "live": "进行中", "ended": "已结束"}
ORDER_STATUS = {
    "unchecked": "待核对", "pending_settlement": "待结算", "partial_settlement": "部分结算", "awaiting_statement": "等待出账",
    "no_settlement": "无需结算", "matched": "已对平", "amount_mismatch": "金额差异", "missing_funds": "资金流水缺失",
    "missing_order_flow": "订单结算明细缺失", "incomplete": "资料不完整",
}
ISSUES = {
    "unassigned": "无法归属", "outside_day": "记账日超出账期", "detail_missing": "流水详情缺失",
    "unsupported_type": "账期资金类型已变更", "pending_link": "等待重新确认归属",
    "statement_missing": "账期缺少此流水", "ambiguous_flow": "存在多条归属证据",
}
KIND = {1: "订单收入", 3: "订单退款", 10: "达人佣金", 11: "平台技术服务费", 12: "机构服务费"}
FUND_REVIEW = {"unhandled": "待领取", "reviewing": "复核中", "reopened": "证据已变更",
               "waiting": "等待重新核对", "resolved": "已自动处理", "closed": "已关闭"}

SUMMARY_COLUMNS = [
    ("场次编号", 38), ("直播场次", 32), ("店铺", 18), ("开播时间", 20, "time"), ("直播状态", 14),
    ("已支付订单", 14, "count"), ("实付成交额（元）", 17, "money"), ("成功退款（元）", 17, "money"), ("退款率", 11, "rate"),
    ("订单实收净额（元）", 19, "money"), ("资金退款净支出（元）", 21, "money"), ("达人佣金净支出（元）", 21, "money"),
    ("平台技术服务费净支出（元）", 24, "money"), ("机构服务费净支出（元）", 22, "money"),
    ("待结算或出账", 16, "count"), ("尚未核对", 13, "count"), ("有新数据", 13, "count"),
    ("待复核订单", 13, "count"), ("待复核流水", 13, "count"), ("未计入流水", 13, "count"), ("缺少金额的单据", 17, "count"),
]
TRADE_COLUMNS = [
    ("场次编号", 38), ("直播场次", 32), ("店铺", 18), ("单据类型", 13), ("微信小店订单号", 23),
    ("售后单号", 23), ("支付或售后更新时间", 23, "time"), ("实付成交额（元）", 17, "money"),
    ("成功退款（元）", 17, "money"), ("单据状态", 17), ("订单结算状态", 21), ("有新数据", 13),
]
FUND_COLUMNS = [
    ("场次编号", 38), ("直播场次", 32), ("店铺", 18), ("资金流水号", 24), ("关联订单号", 23),
    ("记账日", 13, "day"), ("记账时间", 20, "time"), ("资金类型", 19), ("收入（元）", 15, "money"),
    ("支出（元）", 15, "money"), ("资金来源", 17), ("计入场次汇总", 16), ("待核对原因", 26), ("复核状态", 15),
]
PRODUCT_KEYS = [("小店 AppID", 23), ("小店商品号", 23), ("小店 SKU 号", 23), ("商品", 30), ("规格", 20)]
PRODUCT_COLUMNS = [
    ("场次编号", 38), ("直播场次", 30), ("店铺", 20), ("开播时间", 20, "time"), *PRODUCT_KEYS,
    ("已售件数", 14, "count"), ("成交订单", 14, "count"), ("成功退款单", 14, "count"),
    ("已知退款件数", 16, "count"), ("已知关联退款金额（元）", 24, "money"),
    ("缺少退款件数的单据", 23, "count"), ("缺少退款金额的单据", 23, "count"),
]
PRODUCT_DETAIL_COLUMNS = [
    ("场次编号", 38), ("直播场次", 30), ("店铺", 20), ("单据类型", 14), ("微信小店订单号", 23),
    ("售后单号", 23), *PRODUCT_KEYS, ("匹配结果", 17), ("已售件数", 14, "count"),
    ("退款件数", 14, "count"), ("售后单金额（元）", 20, "money"), ("支付或售后更新时间", 23, "time"),
]
PRODUCT_ATTRIBUTION = {"sku": "匹配规格", "product": "仅匹配商品", "unassigned": "留在订单层"}


class ExportTooLarge(ValueError):
    pass


def yuan(cents):
    return Decimal(cents) / 100 if cents is not None else None


class ReportSheet:
    def __init__(self, workbook, name, columns, notes, formats):
        self.sheet = workbook.add_worksheet(name)
        self.columns = columns
        self.formats = formats
        self.header = len(notes) + 1
        self.row = self.header + 1
        self.sheet.hide_gridlines(2)
        self.sheet.set_row(0, 27)
        self.sheet.merge_range(0, 0, 0, min(7, len(columns) - 1), name, formats["title"])
        for index, note in enumerate(notes, 1):
            self.sheet.set_row(index, 19)
            self.sheet.merge_range(index, 0, index, min(10, len(columns) - 1), note, formats["note"])
        self.sheet.set_row(self.header, 28)
        for index, (label, width, *kind) in enumerate(columns):
            self.sheet.set_column(index, index, width, formats[kind[0]] if kind else formats["text"])
            self.sheet.write_string(self.header, index, label, formats["header"])
        self.sheet.freeze_panes(self.row, 1)

    def add(self, values):
        if self.row >= XLSX_ROWS:
            raise ExportTooLarge("明细超出 Excel 单表容量，请缩小开播日期范围后重试")
        for index, (value, (_, _, *kind)) in enumerate(zip(values, self.columns, strict=True)):
            style = self.formats[kind[0]] if kind else self.formats["text"]
            if isinstance(value, datetime):
                value = value.astimezone(SHANGHAI).replace(tzinfo=None)
            if isinstance(value, str):
                self.sheet.write_string(self.row, index, value, style)
            else:
                self.sheet.write(self.row, index, value, style)
        self.row += 1

    def finish(self):
        self.sheet.autofilter(self.header, 0, self.row - 1, len(self.columns) - 1)


def book_formats(workbook):
    common = {"font_name": "微软雅黑", "font_size": 10, "valign": "vcenter"}
    return {
        "title": workbook.add_format({**common, "bg_color": "#143528", "font_color": "#FFFFFF", "bold": True, "font_size": 16}),
        "note": workbook.add_format({**common, "bg_color": "#EFF5EF", "font_color": "#304438"}),
        "header": workbook.add_format({**common, "bg_color": "#256247", "font_color": "#FFFFFF", "bold": True, "text_wrap": True}),
        "text": workbook.add_format({**common, "num_format": "@"}),
        "count": workbook.add_format({**common, "num_format": "#,##0"}),
        "money": workbook.add_format({**common, "num_format": "#,##0.00"}),
        "rate": workbook.add_format({**common, "num_format": "0.00%"}),
        "day": workbook.add_format({**common, "num_format": "yyyy-mm-dd"}),
        "time": workbook.add_format({**common, "num_format": "yyyy-mm-dd hh:mm"}),
    }


def write_comparison_workbook(db, scope, merchant_id, path: Path, exported_at: datetime) -> None:
    query = comparison_query(scope, merchant_id)
    first_batch = db.execute(query.limit(BATCH_SIZE)).mappings().all()
    shop = (first_batch[0]["store_name"] if first_batch else "所选店铺") if scope.store_id else "当前权限内全部店铺"
    start, end = scope.start_day or "不限", scope.end_day or "不限"
    notes = [
        f"店铺 {shop}    开播日期 {start} 至 {end}    导出时间 {exported_at.astimezone(SHANGHAI):%Y-%m-%d %H:%M:%S}（北京时间）",
        "退款率按成功退款额除以实付成交额计算。金额或分母缺失时留空；资金汇总取已归属的出账流水。",
    ]
    with Workbook(str(path), {"constant_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
                              "strings_to_numbers": False, "tmpdir": str(path.parent)}) as workbook:
        formats = book_formats(workbook)
        summary_sheet = ReportSheet(workbook, "场次汇总", SUMMARY_COLUMNS, notes, formats)
        trade_sheet = ReportSheet(workbook, "订单与售后", TRADE_COLUMNS, [
            "账目来源为已归因的微信小店订单和已同步的成功退款。支付时间与售后更新时间均为北京时间。",
        ], formats)
        funds_sheet = ReportSheet(workbook, "资金流水", FUND_COLUMNS, [
            "按资金记账日列示。同一流水优先使用已发布的整日账期；筛选“计入场次汇总”为“是”可复核金额。",
        ], formats)
        batch, offset = first_batch, 0
        while batch:
            rows, (orders, refunds, funds) = comparison_batch(db, batch)
            source = {row["session_id"]: (str(row["session_id"]), row["title"], row["store_name"]) for row in rows}
            for row in rows:
                summary = row["summary"]
                summary_sheet.add((
                    *source[row["session_id"]], row["started_at"], LIVE_STATUS[row["status"]], summary["paid_orders"],
                    yuan(summary["paid_cents"]), yuan(summary["refund_cents"]), row["refund_rate"], yuan(row["receipt_cents"]),
                    yuan(row["refund_out_cents"]), yuan(row["promoter_net_cents"]), yuan(row["platform_net_cents"]),
                    yuan(row["supplier_net_cents"]), summary["waiting"], summary["unchecked"], summary["stale"],
                    summary["open_order_reviews"], summary["open_fund_reviews"], summary["unassigned_flows"],
                    summary["unknown_paid"] + summary["unknown_refunds"],
                ))
            with db.execute(select(orders).order_by(orders.c.session_id, orders.c.order_id)
                            .execution_options(yield_per=500)) as result:
                for row in result.mappings():
                    trade_sheet.add((
                        *source[row["session_id"]], "订单", row["order_id"], None, row["paid_at"],
                        yuan(row["order_amount_cents"]) if row["cash_paid"] else None, None,
                        "已支付" if row["cash_paid"] else "实付待确认",
                        ORDER_STATUS.get(row["settlement_status"], row["settlement_status"]), "是" if row["stale"] else None,
                    ))
            with db.execute(select(refunds).where(refunds.c.status.in_(REFUND_SUCCESSES))
                            .order_by(refunds.c.session_id, refunds.c.refund_id).execution_options(yield_per=500)) as result:
                for row in result.mappings():
                    trade_sheet.add((
                        *source[row["session_id"]], "售后", row["order_id"], row["refund_id"], row["wechat_updated_at"],
                        None, yuan(row["amount_cents"]), "退货退款完成" if row["status"] == "MERCHANT_RETURN_SUCCESS" else "退款完成",
                        None, None,
                    ))
            with db.execute(select(funds).order_by(funds.c.session_id, funds.c.booked_day, funds.c.flow_id)
                            .execution_options(yield_per=500)) as result:
                for row in result.mappings():
                    amount = yuan(row["cents"])
                    funds_sheet.add((
                        *source[row["session_id"]], row["flow_id"], row["order_id"], row["booked_day"], row["booked_at"],
                        KIND.get(row["kind"], "其他资金" if row["kind"] is not None else None),
                        amount if row["direction"] == 1 else None, amount if row["direction"] == 2 else None,
                        "整日账期" if row["source"] == "statement" else "逐单结算快照",
                        "是" if row["issue"] is None else "否", ISSUES.get(row["issue"], row["issue"]),
                        FUND_REVIEW.get(row["review_status"], row["review_status"]),
                    ))
            offset += len(batch)
            batch = db.execute(query.limit(BATCH_SIZE).offset(offset)).mappings().all() if len(batch) == BATCH_SIZE else []
        for sheet in (summary_sheet, trade_sheet, funds_sheet):
            sheet.finish()


def write_product_workbook(db, scope, merchant_id, session_id, path: Path, exported_at: datetime) -> None:
    sessions = product_sessions(scope, merchant_id, session_id)
    datasets = product_datasets(sessions)
    labels = db.execute(select(sessions.c.store_name, sessions.c.title).limit(1)).first()
    shop = labels.store_name if (scope.store_id or session_id) and labels else (
        "所选店铺" if scope.store_id else "当前权限内全部店铺"
    )
    scenes = f"场次 {labels.title}" if session_id and labels else f"开播日期 {scope.start_day or '不限'} 至 {scope.end_day or '不限'}"
    stamp = f"店铺 {shop}    {scenes}    导出时间 {exported_at.astimezone(SHANGHAI):%Y-%m-%d %H:%M:%S}（北京时间）"
    basis = "按微信已支付订单统计销量。仅匹配商品的退款计入商品汇总，缺少对应商品的退款留在订单层。"
    with Workbook(str(path), {"constant_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
                              "strings_to_numbers": False, "tmpdir": str(path.parent)}) as workbook:
        formats = book_formats(workbook)
        products = ReportSheet(workbook, "场次商品", PRODUCT_COLUMNS, [stamp, basis], formats)
        skus = ReportSheet(workbook, "场次 SKU", PRODUCT_COLUMNS, [stamp, basis], formats)
        detail = ReportSheet(workbook, "订单商品与售后", PRODUCT_DETAIL_COLUMNS, [
            "订单行按商品和 SKU 汇总。售后数量和金额来自成功退款单，缺项留空。",
        ], formats)

        for sheet, level in ((products, "product"), (skus, "sku")):
            with db.execute(datasets.summary(level, by_session=True).execution_options(yield_per=500)) as result:
                for row in result.mappings():
                    sheet.add((
                        str(row["session_id"]), row["session_title"], row["store_name"], row["started_at"],
                        *(row[key] for key in ("shop_appid", "product_id", "sku_id", "title", "sku_label")),
                        row["paid_quantity"], row["paid_orders"], row["refunds"], row["refund_quantity"], yuan(row["refund_cents"]),
                        row["unknown_refund_quantity"], row["unknown_refund_cents"],
                    ))
            sheet.finish()
        for view, label in (("orders", "商品订单"), ("refunds", "成功售后"), ("unassigned", "成功售后")):
            with db.execute(datasets.detail(view, "product").execution_options(yield_per=500)) as result:
                for row in result.mappings():
                    is_order = view == "orders"
                    detail.add((
                        str(row["session_id"]), row["session_title"], row["store_name"], label, row["order_id"], row.get("refund_id"),
                        *(row[key] for key in ("shop_appid", "product_id", "sku_id", "title", "sku_label")),
                        PRODUCT_ATTRIBUTION.get(row.get("attribution")), row["quantity"] if is_order else None,
                        None if is_order else row["quantity"], yuan(row.get("amount_cents")),
                        row["paid_at"] if is_order else row["wechat_updated_at"],
                    ))
        detail.finish()

"""Run the expiry worker's verified reconciliation for overdue payment attempts."""

import argparse

from app.scripts.expire_orders import pending_counts, run_once
from app.services.wechatpay import WechatPay


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.apply:
        pending = pending_counts()["payment_initiated"]
        print(f"已发起微信支付、超时待对账订单: {pending}；未修改数据库")
        return

    gateway = WechatPay()
    result = run_once(200, gateway_factory=lambda: gateway, initiated_only=True)
    print(f"确认关闭并释放 {result['expired']}，确认支付 {result['paid']}，"
          f"继续保留库存 {result['held']}，处理失败 {result['error']}")
    if result["error"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

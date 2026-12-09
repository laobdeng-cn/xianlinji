"""Public provenance fields and order-specific snapshots taken at dispatch."""

from collections import defaultdict
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.order import OrderItem
from app.models.product_batch import PackedBatch, ProductBatch


def trace_fields(batch: ProductBatch) -> dict:
    return {"id": str(batch.id), "code": batch.code, "origin": batch.origin, "growing": batch.growing,
            "harvested_on": batch.harvested_on.isoformat() if batch.harvested_on else None}


def published_batches(db: Session, product_ids, *, lock: bool = False) -> dict:
    result = defaultdict(list)
    if not product_ids:
        return result
    query = select(ProductBatch).where(ProductBatch.product_id.in_(product_ids), ProductBatch.status == "published")
    if lock:
        query = query.order_by(ProductBatch.id).with_for_update()
    else:
        query = query.order_by(ProductBatch.harvested_on.desc().nulls_last(), ProductBatch.id)
    for batch in db.scalars(query):
        result[batch.product_id].append(batch)
    return result


def packed_batches(db: Session, item_ids) -> dict:
    output = defaultdict(list)
    if item_ids:
        for row in db.scalars(select(PackedBatch).where(PackedBatch.order_item_id.in_(item_ids))
                              .order_by(PackedBatch.batch_id)):
            output[row.order_item_id].append({**row.trace, "quantity": row.quantity})
    return output


def pack_batches(db: Session, lines: list[OrderItem], quantities: dict, selections: dict[UUID, dict[UUID, int]]):
    ids = {line.id for line in lines}
    if selections.keys() - ids:
        raise HTTPException(422, "批次包含不属于本订单的商品")
    available = published_batches(db, {line.product_id for line in lines}, lock=True)
    for line in lines:
        picked = selections.get(line.id, {})
        allowed = {batch.id: batch for batch in available[line.product_id]}
        if not picked and (not allowed or not quantities[line.id]):
            continue
        if picked.keys() - allowed.keys() or sum(picked.values()) != quantities[line.id]:
            raise HTTPException(422, f"【{line.product_name_snapshot}】请选择已发布批次，批次数量之和须等于实际发货数量")
        for batch_id, quantity in picked.items():
            db.add(PackedBatch(order_item_id=line.id, batch_id=batch_id, quantity=quantity, trace=trace_fields(allowed[batch_id])))

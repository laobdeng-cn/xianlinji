"""Bind an existing store owner to an interactive login; never registers strangers.

Run: python -m app.scripts.setup_merchant --store-slug qinghe-farm-demo --apply
"""

import argparse
import getpass
import os
import re
import secrets

from sqlalchemy import func, select

from app.core.config import BACKEND_DIR
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.merchant import Merchant
from app.models.store import Store
from app.models.user import User


def create_secret_if_needed() -> bool:
    if "JWT_SECRET" in os.environ:
        if len(os.environ["JWT_SECRET"]) < 32:
            raise RuntimeError("运行环境的 JWT_SECRET 至少需要 32 字符")
        return False
    env_path = BACKEND_DIR / ".env"
    if not env_path.is_file():
        raise RuntimeError("backend/.env 不存在，请先配置数据库连接。")
    content = env_path.read_text(encoding="utf-8")
    for line in content.splitlines():
        if line.strip().startswith("JWT_SECRET="):
            if len(line.split("=", 1)[1].strip().strip('"\'')) < 32:
                raise RuntimeError("已有 JWT_SECRET 但长度不足 32 字符，请先手工修正 backend/.env")
            return False
    with env_path.open("a", encoding="utf-8") as stream:
        stream.write(f"\nJWT_SECRET={secrets.token_urlsafe(48)}\n")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="为已有商家店铺设置管理员登录，密码不会显示或写入命令历史")
    parser.add_argument("--store-slug", default="qinghe-farm-demo")
    parser.add_argument("--apply", action="store_true", help="确认修改现有商家账号和本地 .env")
    args = parser.parse_args()
    if not args.apply:
        print("未作修改。需要执行时添加 --apply。")
        return

    with SessionLocal.begin() as db:
        store = db.scalar(select(Store).where(Store.slug == args.store_slug))
        if store is None:
            raise SystemExit(f"店铺 {args.store_slug!r} 不存在，先执行演示种子数据初始化。")
        merchant = db.get(Merchant, store.merchant_id)
        owner = db.get(User, merchant.owner_user_id) if merchant else None
        if merchant is None or owner is None or merchant.status != "approved":
            raise SystemExit("商家或用户不存在，或商家尚未审核通过。")
        print(f"准备为【{store.name}】配置管理员登录，当前账号：{owner.email or '未设置'}")
        value = input(f"登录邮箱（回车保留 {owner.email or '未设置'}）：").strip().lower()
        email = value or owner.email
        if not email or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            raise SystemExit("邮箱格式不正确，未修改数据。")
        other = db.scalar(select(User).where(func.lower(User.email) == email, User.id != owner.id))
        if other is not None:
            raise SystemExit("邮箱已被其他用户使用，未修改数据。")
        password = getpass.getpass("设置管理员密码（至少 12 位）：")
        if len(password) < 12 or len(password) > 256:
            raise SystemExit("密码必须在 12 至 256 个字符之间，未修改数据。")
        if password != getpass.getpass("再次输入密码："):
            raise SystemExit("两次密码不一致，未修改数据。")
        owner.email = email
        owner.password_hash = hash_password(password)
    created = create_secret_if_needed()
    print(f"已为【{store.name}】配置登录账号：{email}")
    if created:
        print("已在本地 backend/.env 中生成 JWT_SECRET（不会上传 GitHub）。")
    print("请重启 FastAPI 后端，然后打开商家后台登录。")


if __name__ == "__main__":
    main()

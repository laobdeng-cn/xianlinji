"""Provision a separate platform reviewer locally; no public registration endpoint.

Run: python -m app.scripts.setup_platform_admin --apply
"""

import argparse
import getpass
import re

from sqlalchemy import func, select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User
from app.scripts.setup_merchant import create_secret_if_needed


def main():
    parser = argparse.ArgumentParser(description="创建独立的鲜邻集平台审核员账号")
    parser.add_argument("--apply", action="store_true", help="明确同意创建特权账号")
    args = parser.parse_args()
    if not args.apply:
        print("未作修改，执行时添加 --apply。")
        return
    email = input("新的审核员登录邮箱：").strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise SystemExit("邮箱格式不正确")
    password = getpass.getpass("设置审核员密码（至少 12 位）：")
    if not 12 <= len(password) <= 256 or password != getpass.getpass("再次输入密码："):
        raise SystemExit("密码长度不正确或两次输入不一致")
    with SessionLocal.begin() as db:
        if db.scalar(select(User.id).where(func.lower(User.email) == email)):
            raise SystemExit("邮箱已经存在。请使用与商家不同的独立审核员账号")
        db.add(User(email=email, nickname="平台资质审核员", is_platform_admin=True, password_hash=hash_password(password)))
    if create_secret_if_needed():
        print("已在 backend/.env 生成 JWT_SECRET（不会上传到 GitHub）")
    print(f"审核员 {email} 创建成功。请访问 http://localhost:5174/platform-review")


if __name__ == "__main__":
    main()

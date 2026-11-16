"""Create one LOCAL ONLY test consumer. Do not use real WeChat credentials here.

python -m app.scripts.setup_consumer --apply
Set CONSUMER_DEV_AUTH_ENABLED=true in backend/.env, then restart FastAPI.
"""

import argparse
import getpass
import uuid
from sqlalchemy import func, select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Create consumer; without this flag makes no changes")
    args = parser.parse_args()
    if not args.apply:
        print("仅本地开发使用。确认后运行 python -m app.scripts.setup_consumer --apply")
        return
    email = input("本地测试消费者邮箱：").strip().lower()
    if "@" not in email or len(email) > 255:
        raise SystemExit("邮箱格式无效")
    password = getpass.getpass("消费者开发密码（至少12位）：")
    verify = getpass.getpass("再次输入密码：")
    if len(password) < 12 or password != verify:
        raise SystemExit("密码至少12位且两次必须一致")
    with SessionLocal() as db:
        if db.scalar(select(User).where(func.lower(User.email) == email)):
            raise SystemExit("邮箱已被其他账号占用，请使用新的测试邮箱")
        user = User(
            email=email,
            wechat_openid="dev:" + uuid.uuid4().hex,
            nickname="本地测试消费者",
            password_hash=hash_password(password),
        )
        db.add(user)
        db.commit()
    print("开发消费者创建成功。配置 CONSUMER_DEV_AUTH_ENABLED=true，并重启 FastAPI。")


if __name__ == "__main__":
    main()

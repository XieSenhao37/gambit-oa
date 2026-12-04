#!/usr/bin/env python3
"""List eligible test coupons by default; --apply configures the authorized test lottery."""
import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REMOTE = r'''docker exec -i gambit-oa-test python - <<'CHECK'
import json, sys
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from sqlalchemy import text
from app import create_app, db
from app.models import Config, PointLotteryDraw, PointLotteryPrize

apply = APPLY_VALUE
rules = "每次消耗10积分，奖品为优惠券，中奖券自动放入「我的优惠券」。"
app = create_app()
with app.app_context():
    uri = urlsplit(app.config["SQLALCHEMY_DATABASE_URI"])
    base = app.config["GAMBIT_SERVER_BASE_URL"].rstrip("/")
    if not (
        uri.hostname == "gz-cynosdbmysql-grp-n55s87kv.sql.tencentcdb.com"
        and uri.port == 21085
        and uri.path == "/gambit"
        and base == "https://test-golang-137415-10-1301993689.sh.run.tcloudbase.com"
    ):
        sys.exit("CONFIG_BLOCKED: target differs from the authorized test environment")

    now = datetime.now(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None)
    sql = text("""
        SELECT p.id, p.title, p.activity_name, p.`count` AS coupon_count,
               COALESCE(p.raffle_reserved, 0) AS raffle_reserved,
               (SELECT COUNT(*) FROM coupon_records r
                WHERE r.promotion_id = p.id AND r.deleted_at IS NULL) AS issued_count
        FROM coupon_promotions p
        WHERE p.deleted_at IS NULL
          AND p.id <> 11
          AND p.start_date <= :now
          AND p.end_date > :now
        ORDER BY p.id ASC
    """)

    def list_candidates(lock=False):
        query = str(sql)
        if lock:
            query += " FOR UPDATE"
        rows = db.session.execute(text(query), {"now": now}).mappings().all()
        candidates = []
        for row in rows:
            available = max(0, row["coupon_count"] - row["raffle_reserved"] - row["issued_count"])
            if available > 0:
                candidates.append({
                    "Id": row["id"],
                    "Title": row["title"],
                    "ActivityName": row["activity_name"],
                    "Available": available,
                })
        return sorted(candidates, key=lambda item: (-item["Available"], item["Id"]))

    if not apply:
        db.session.execute(text("SET TRANSACTION READ ONLY"))
        candidates = list_candidates()
        current_prizes = PointLotteryPrize.query.count()
        current_draws = PointLotteryDraw.query.count()
        current_config = Config.query.filter_by(config_key="PointLotteryConfig").first()
        db.session.rollback()
        print(json.dumps({
            "Target": "Guangzhou test database:21085/gambit",
            "EligibleCouponsByAvailableCount": candidates,
            "ExistingLotteryPrizeRows": current_prizes,
            "ExistingLotteryDrawRows": current_draws,
            "ExistingConfig": current_config.config_value if current_config else None,
            "Apply": False,
        }, ensure_ascii=False))
    else:
        with db.session.begin():
            if PointLotteryPrize.query.count() or PointLotteryDraw.query.count():
                sys.exit("CONFIG_BLOCKED: lottery rows already exist; refusing to duplicate prizes")
            candidates = list_candidates(lock=True)[:2]
            if not candidates:
                sys.exit("CONFIG_BLOCKED: no eligible coupon promotions with remaining stock")
            prizes = []
            for index, coupon in enumerate(candidates, start=1):
                title = coupon["Title"].strip()
                if not title or len(title) > 30:
                    sys.exit("CONFIG_BLOCKED: coupon title cannot be used as a prize name")
                prize = PointLotteryPrize(
                    name=title,
                    prize_type="coupon",
                    coupon_promotion_id=coupon["Id"],
                    weight=30,
                    stock=-1,
                    issued_count=0,
                    sort=index,
                    status=1,
                    created_at=datetime.utcnow(),
                    updated_at=datetime.utcnow(),
                )
                db.session.add(prize)
                prizes.append({
                    "Id": coupon["Id"],
                    "Title": title,
                    "Available": coupon["Available"],
                    "Sort": index,
                })
            db.session.add(PointLotteryPrize(
                name="谢谢参与",
                prize_type="none",
                coupon_promotion_id=None,
                weight=40,
                stock=-1,
                issued_count=0,
                sort=3,
                status=1,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            ))
            value = {
                "Enabled": True,
                "CostPoints": 10,
                "DailyLimit": 0,
                "RulesText": rules,
            }
            row = Config.query.filter_by(config_key="PointLotteryConfig").first()
            if row:
                row.config_value = value
                row.updated_at = datetime.utcnow()
            else:
                db.session.add(Config(
                    config_key="PointLotteryConfig",
                    config_value=value,
                    created_at=datetime.utcnow(),
                    updated_at=datetime.utcnow(),
                ))
        actual_config = Config.query.filter_by(config_key="PointLotteryConfig").first()
        actual_prizes = PointLotteryPrize.query.filter_by(status=1, deleted_at=None).order_by(
            PointLotteryPrize.sort.asc(), PointLotteryPrize.id.asc(),
        ).all()
        if actual_config.config_value != value or len(actual_prizes) != len(candidates) + 1:
            sys.exit("CONFIG_FAILED: lottery settings did not verify")
        print(json.dumps({
            "Target": "Guangzhou test database:21085/gambit",
            "SelectedCoupons": prizes,
            "NonePrize": {"Name": "谢谢参与", "Weight": 40, "Stock": -1, "Sort": 3},
            "Config": actual_config.config_value,
            "EnabledPrizeCount": len(actual_prizes),
            "Apply": True,
        }, ensure_ascii=False))
    db.session.remove()
CHECK'''.replace("APPLY_VALUE", str(False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location("test_deploy", ROOT / "scripts/deploy-test-server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.config()
    remote = REMOTE.replace("APPLY_VALUE", str(args.apply))
    env = dict(
        os.environ,
        DISPLAY="codex",
        SSH_ASKPASS_REQUIRE="force",
        SSH_ASKPASS=str(ROOT / "scripts/ssh-askpass-test-server.sh"),
    )
    result = subprocess.run(
        [
            "ssh", "-T", "-o", "BatchMode=no", "-o", "PreferredAuthentications=password",
            "-o", "NumberOfPasswordPrompts=1", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=15", "root@49.232.4.107", "bash -s",
        ],
        input=remote,
        text=True,
        env=env,
    )
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()

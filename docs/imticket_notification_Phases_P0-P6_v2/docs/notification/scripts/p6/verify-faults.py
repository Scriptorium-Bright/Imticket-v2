#!/usr/bin/env python3
"""Repeat core P3–P5 scenarios with final JAR, local MySQL/HTTP and isolated RabbitMQ."""
import argparse
import importlib.util
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
P3 = HERE.parent / "p3"
P4 = HERE.parent / "p4"
P5 = HERE.parent / "p5"
sys.path.insert(0, str(P3))


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_outbox_and_delivery(directory):
    p4 = load_module("p4_delivery", P4 / "verify-delivery.py")
    test = p4.DeliveryLab(directory, False)
    try:
        test.mysql("CREATE DATABASE IF NOT EXISTS p3_outbox;", database=False)
        test.prepare()
        test.run_case("p3-f04-after-commit", test.f04)
        test.run_case("p3-f03-confirm-lost", test.f03)
        test.run_case("p3-f05-rollback-and-recovery", test.f05)
        # The P3 cases use fixture indexes 0, 3, 4, and 5.
        test.seat_index = 6
        test.run_case("p4-f04-before-provider", lambda: test.crash_case(
            "barrier-f04", "gateway.HttpEmailGateway", "send", "PROCESSING", 0, 1))
        test.run_case("p4-f05-after-provider", lambda: test.crash_case(
            "barrier-f05-provider", "service.DeliveryTransactions", "markProviderAccepted", "PROCESSING", 1, 2))
        test.run_case("p4-f05-before-ack", lambda: test.crash_case(
            "barrier-f05-ack", "consumer.EmailConsumer", "acknowledge", "ACCEPTED", 1, 1))
        test.run_case("p4-f06-response-lost", lambda: test.response_loss(True))
        test.run_case("p4-f01-503", lambda: test.lasting_503(require_empty_dlq=True))
        test.run_case("p4-f02-429", test.retry_after)
    finally:
        test.close()


def check_p5(directory):
    p5 = load_module("p5_channels", P5 / "verify-channels.py")
    test = p5.Lab(directory, remaining=True)
    try:
        test.prepare()
        test.run_case("channels", test.channels)
        test.run_case("inbox-api", test.inbox_api)
        test.env["RESERVATION_EXPIRATION_SCHEDULER_ENABLED"] = "true"
        test.stop()
        test.start()
        test.run_case("seat-release", test.expiry_and_seats)
        test.run_case("sale-opening", test.sale)
    finally:
        test.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("part", choices=("p3-p4", "p5", "all"), default="all", nargs="?")
    args = parser.parse_args()
    if not re.fullmatch(r"imticket-outbox-local\.[A-Za-z0-9]{8}", args.directory.name):
        raise SystemExit("Use an isolated MySQL directory with dedicated RabbitMQ.")
    if args.part in {"p3-p4", "all"}:
        check_outbox_and_delivery(args.directory)
    if args.part in {"p5", "all"}:
        check_p5(args.directory)

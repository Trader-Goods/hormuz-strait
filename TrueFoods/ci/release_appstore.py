#!/usr/bin/env python3
"""Release TrueFoods 1.0 build 28 only if Apple has already approved it.

Does not resubmit, and does not touch any other app.
"""

import importlib.util
import json
import pathlib

APP = "6833977562"
VERSION = "1.0"
BUILD = "28"

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("signing", ROOT / "TrueFoods/ci/prepare_appstore_signing.py")
signing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(signing)


def call(auth, method, path, body=None):
    try:
        return signing.api(method, path, auth, body)
    except SystemExit as error:
        payload = getattr(error, "payload", {}) or {}
        print(json.dumps(payload, sort_keys=True)[:2000])
        raise


def version_record(auth):
    found = call(auth, "GET", f"/v1/apps/{APP}/appStoreVersions?filter[platform]=IOS&filter[versionString]={VERSION}&limit=5")
    for item in found.get("data", []):
        if item.get("attributes", {}).get("versionString") == VERSION:
            return item
    raise SystemExit(f"version {VERSION} was not found")


def attached_build(auth, version_id):
    found = call(auth, "GET", f"/v1/appStoreVersions/{version_id}/build")
    build = found.get("data") or {}
    number = str((build.get("attributes") or {}).get("version") or "")
    return number, build.get("id")


def review_notes(auth, version_id):
    try:
        found = signing.api("GET", f"/v1/apps/{APP}/reviewSubmissions?filter[platform]=IOS&limit=10", auth)
    except SystemExit as error:
        print(json.dumps(getattr(error, "payload", {}) or {})[:1500])
        return
    for item in found.get("data", []):
        attributes = item.get("attributes") or {}
        print("review submission", item.get("id"), attributes.get("state"))
        state = attributes.get("state") or ""
        if state in ("UNRESOLVED_ISSUES", "REJECTED"):
            try:
                items = signing.api("GET", f"/v1/reviewSubmissions/{item['id']}/items?limit=10", auth)
                print(json.dumps(items, sort_keys=True)[:2000])
            except SystemExit as error:
                print(json.dumps(getattr(error, "payload", {}) or {})[:1500])


def main():
    auth = signing.token()
    version = version_record(auth)
    version_id = version["id"]
    state = (version.get("attributes") or {}).get("appStoreState")
    number, _build_id = attached_build(auth, version_id)
    print(f"STATE {state}")
    print(f"BUILD {number}")
    if number != BUILD:
        print(f"BLOCKED attached build is {number or 'none'}, not {BUILD}. Not released.")
        return
    if state in ("WAITING_FOR_REVIEW", "IN_REVIEW", "PROCESSING_FOR_APP_STORE"):
        print("NOT_RELEASED still with Apple")
        return
    if state in ("REJECTED", "METADATA_REJECTED", "INVALID_BINARY", "DEVELOPER_REJECTED"):
        print("NOT_RELEASED rejected")
        review_notes(auth, version_id)
        return
    if state == "READY_FOR_SALE":
        print("ALREADY_LIVE https://apps.apple.com/app/id6833977562")
        return
    if state != "PENDING_DEVELOPER_RELEASE":
        print("NOT_RELEASED unexpected state")
        review_notes(auth, version_id)
        return
    call(auth, "POST", "/v1/appStoreVersionReleaseRequests", {
        "data": {
            "type": "appStoreVersionReleaseRequests",
            "relationships": {
                "appStoreVersion": {"data": {"type": "appStoreVersions", "id": version_id}},
            },
        }
    })
    after = version_record(auth)
    after_state = (after.get("attributes") or {}).get("appStoreState")
    print(f"STATE {after_state}")
    print("RELEASED https://apps.apple.com/app/id6833977562")


if __name__ == "__main__":
    main()

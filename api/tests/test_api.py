"""Integration tests against scratch Postgres.

ML_API_DSN       -> ml_api_test: columns of dbt/models/gold/transaction_public.sql (the contract),
ML_API_ALIAS_DSN  -> ml_api_alias: same, minus is_masked (the API must refuse to serve).
ML_API_NOTYPE_DSN -> ml_api_notype: same, minus transaction_type (gold as it is today).
"""

import os

import app.main as main
import pytest
from fastapi.testclient import TestClient

DSN = os.environ.setdefault("ML_API_DSN", "postgresql://ml_api_ro:local-test-only@127.0.0.1:55433/ml_api_test")
DSN_ALIAS = os.environ.get("ML_API_ALIAS_DSN", "postgresql://ml_api_ro:local-test-only@127.0.0.1:55433/ml_api_alias")
DSN_NOTYPE = os.environ.get("ML_API_NOTYPE_DSN", "postgresql://ml_api_ro:local-test-only@127.0.0.1:55433/ml_api_notype")

MASK = "Private individual"
ALL = [
    "t02",
    "t01",
    "t03",
    "t05",
    "t04",
    "t12",
    "t06",
    "t13",
    "t14",
    "t15",
    "t17",
    "t16",
    "t18",
    "t19",
    "t20",
    "t21",
    "t23",
    "t22",
    "t28",
    "t27",
    "t26",
    "t25",
    "t24",
    "t08",
    "t07",
    "t11",
    "t10",
    "t09",
]
RAMSEY = [
    "t02",
    "t01",
    "t03",
    "t05",
    "t04",
    "t12",
    "t06",
    "t13",
    "t14",
    "t15",
    "t17",
    "t16",
    "t18",
    "t19",
    "t20",
    "t21",
    "t23",
    "t22",
    "t28",
    "t27",
    "t26",
    "t25",
    "t24",
    "t11",
]
PAYMENTS = ["t02", "t01", "t03", "t05", "t04", "t12", "t06", "t13", "t14", "t15", "t08", "t07", "t11", "t10", "t09"]
# t02 gold-masked individual; t12 gold-masked suppressed organization;
# t03 individual type gold failed to mask; t08 unknown type; t15 null type.
# Payroll (gold is_masked is the source of truth): t16, t22 gross with employee named, gold
# unmasked -> visible; t17 deduction and t23 gross from a source without employee names, gold
# masked -> masked.
# Second payroll check: t26 deduction that gold wrongly left unmasked, t27 payroll with NULL
# component -> masked by the API. t28 aggregate but gold is_masked true -> masked.
# t24, t25 aggregate (payee 'Payroll') -> unmasked.
MASKED = {"t02", "t03", "t08", "t12", "t15", "t17", "t23", "t26", "t27", "t28"}
ALLOWED_FIELDS = {
    "transaction_id",
    "government_unit",
    "transaction_date",
    "fiscal_year",
    "transaction_type",
    "payee_name",
    "payee_type",
    "payee_id",
    "is_masked",
    "payee_address",
    "fund_code",
    "fund_name",
    "department_code",
    "department_name",
    "account_code",
    "account_name",
    "ucoa_code",
    "amount",
    "currency",
    "check_number",
    "invoice_number",
    "payment_method",
    "description",
    "source_channel",
    "source_document_id",
    "source_url",
    "dq_flags",
    "payroll_component",
    "is_sensitive_context",
}


def make_client(dsn):
    os.environ["ML_API_DSN"] = dsn
    main.app.state.cols = None
    return TestClient(main.app, raise_server_exceptions=False)


@pytest.fixture()
def c():
    with make_client(DSN) as client:
        yield client


def ids(r):
    assert r.status_code == 200, r.text
    return [x["transaction_id"] for x in r.json()["data"]]


def rows(client):
    r = client.get("/v1/transactions")
    assert r.status_code == 200, r.text
    return {x["transaction_id"]: x for x in r.json()["data"]}


# ------------------------------------------------------------ ordering / paging / ids
def test_default_order_and_text_ids(c):
    r = c.get("/v1/transactions")
    assert ids(r) == ALL
    assert all(isinstance(i, str) for i in ids(r))
    assert r.json()["pagination"] == {"limit": 100, "next_cursor": None, "has_more": False}
    rs = rows(c)
    assert rs["t01"]["amount"] == "2450.00" and rs["t06"]["amount"] == "-120.00"
    assert rs["t01"]["government_unit"] == {"id": "mn-ramsey-county", "name": "Ramsey County", "type": "county"}
    assert rs["t01"]["source_document_id"] == "4htu-nawa"
    assert rs["t01"]["fiscal_year"] == 2026 and rs["t11"]["fiscal_year"] == 2025
    assert rs["t01"]["source_channel"] == "portal" and "ucoa_code" in rs["t01"] and "source_url" in rs["t01"]


def test_keyset_walk_text_ids_ties_and_null_dates(c):
    for page in (1, 2, 3, 4):
        seen, cursor, pages = [], None, 0
        while True:
            params = {"limit": page}
            if cursor:
                params["cursor"] = cursor
            r = c.get("/v1/transactions", params=params)
            seen += ids(r)
            pages += 1
            cursor = r.json()["pagination"]["next_cursor"]
            if not cursor:
                break
            assert pages < 30
        assert seen == ALL, page


def test_filters(c):
    assert ids(c.get("/v1/transactions", params={"government_unit": "ramsey county"})) == RAMSEY
    assert ids(c.get("/v1/transactions", params={"government_unit": "mn-sample-county"})) == [
        "t08",
        "t07",
        "t10",
        "t09",
    ]
    assert (
        ids(
            c.get(
                "/v1/transactions",
                params=[("government_unit", "mn-ramsey-county"), ("government_unit", "Sample County")],
            )
        )
        == ALL
    )
    assert ids(c.get("/v1/transactions", params={"date_from": "2026-03-12", "date_to": "2026-03-13"})) == [
        "t03",
        "t05",
        "t04",
    ]
    assert ids(c.get("/v1/transactions", params={"fund": "road and bridge"})) == ["t04", "t21", "t10"]
    assert ids(c.get("/v1/transactions", params={"fund": "10"})) == ["t04", "t21", "t10"]
    assert ids(c.get("/v1/transactions", params={"department": "Public Works"})) == ["t04", "t21"]
    assert ids(c.get("/v1/transactions", params={"department": "3400"})) == ["t02", "t03", "t12"]


# ------------------------------------------------------------ null amounts
def test_null_amount_returned_without_amount_filter(c):
    rs = rows(c)
    assert "t14" in rs and rs["t14"]["amount"] is None


def test_amount_filters_exclude_null_amounts(c):
    assert ids(c.get("/v1/transactions", params={"amount_min": "3000", "amount_max": "200000"})) == [
        "t05",
        "t04",
        "t16",
        "t24",
        "t07",
    ]
    got = ids(c.get("/v1/transactions", params={"amount_min": "-1000000"}))
    assert "t14" not in got and len(got) == len(ALL) - 1
    got = ids(c.get("/v1/transactions", params={"amount_max": "1000000"}))
    assert "t14" not in got and len(got) == len(ALL) - 1


def test_paging_unaffected_by_null_amount(c):
    seen, cursor = [], None
    while True:
        params = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        r = c.get("/v1/transactions", params=params)
        seen += ids(r)
        cursor = r.json()["pagination"]["next_cursor"]
        if not cursor:
            break
    assert seen == ALL and "t14" in seen


# ------------------------------------------------------------ masking rules
def test_gold_masked_row_shows_placeholder(c):
    x = rows(c)["t02"]
    assert x["payee_name"] == MASK and x["is_masked"] is True


def test_individual_type_masked_even_if_gold_did_not(c):
    x = rows(c)["t03"]
    assert x["payee_name"] == MASK and x["is_masked"] is True


def test_unknown_type_masked_by_default(c):
    x = rows(c)["t08"]
    assert x["payee_name"] == MASK and x["is_masked"] is True


def test_null_type_masked_by_default(c):
    x = rows(c)["t15"]
    assert x["payee_name"] == MASK and x["is_masked"] is True


def test_suppressed_organization_stays_masked(c):
    x = rows(c)["t12"]
    assert x["payee_name"] == MASK and x["is_masked"] is True


def test_is_masked_is_canonical(c):
    # t13: organization with is_masked false -> shown (is_masked is the canonical privacy flag)
    x = rows(c)["t13"]
    assert x["is_masked"] is False and x["payee_name"] == "Richard Alias Only"


def test_masked_rows_null_sensitive_fields(c):
    rs = rows(c)
    for tid in MASKED:
        x = rs[tid]
        for f in ("description", "payee_address", "payee_id"):
            assert x[f] is None, (tid, f, x[f])
    # decision (a), live: masked rows keep check_number and invoice_number
    assert rs["t02"]["check_number"] == "100290" and rs["t02"]["invoice_number"] == "INV-2"
    assert rs["t12"]["check_number"] == "100293" and rs["t12"]["invoice_number"] == "INV-12"
    assert rs["t01"]["invoice_number"] == "INV-1"
    assert rs["t01"]["payee_address"] == "1 Supply Way"
    assert rs["t01"]["payee_id"] == "p-office"
    assert rs["t01"]["check_number"] == "100234"
    assert rs["t01"]["description"] == "Toner cartridges"


def test_masked_rows_keep_public_fields(c):
    x = rows(c)["t02"]
    assert x["transaction_date"] == "2026-03-14"
    assert x["amount"] == "180.00"
    assert x["government_unit"]["name"] == "Ramsey County"
    assert x["fund_code"] == "01" and x["fund_name"] == "General Fund"
    assert x["department_code"] == "3400" and x["department_name"] == "Human Services"
    assert x["account_code"] == "6300" and x["account_name"] == "Client Assistance"


def test_no_linkage_key_or_raw_name_on_masked_rows(c):
    rs = rows(c)
    for tid in MASKED:
        x = rs[tid]
        assert x["payee_id"] is None
        assert "payee_alias_id" not in x
        assert not any("public_id" in k or "hash" in k or "alias" in k for k in x), x.keys()
        blob = str(x)
        for raw in (
            "Jane",
            "John",
            "Doe",
            "Casey",
            "Nulltype",
            "p-jane",
            "p-john",
            "p-casey",
            "p-supp",
            "p-leak",
            "a-jane",
            "a-john",
            "a-casey",
            "a-supp",
            "a-leak",
            "Blair",
            "p-blair",
            "a-blair",
        ):
            assert raw not in blob, (tid, raw)
    assert {rs[t]["payee_name"] for t in MASKED} == {MASK}


def test_unmasked_org_and_government_visible(c):
    rs = rows(c)
    assert rs["t01"]["payee_name"] == "Example Office Supply Co" and rs["t01"]["is_masked"] is False
    assert rs["t05"]["payee_name"] == "City of Saint Paul" and rs["t05"]["is_masked"] is False
    assert rs["t01"]["payee_type"] == "organization"


# ------------------------------------------------------------ payee filter
def test_payee_filter_matches_unmasked(c):
    assert ids(c.get("/v1/transactions", params={"payee": "office supply"})) == ["t01", "t06", "t20"]


def test_payee_filter_never_matches_masked(c):
    for probe in ["Jane", "Sample", "John", "Doe", "Casey", "Nulltype", "Private", "individual", "private individual"]:
        got = set(ids(c.get("/v1/transactions", params={"payee": probe})))
        assert not got & MASKED, (probe, got)


def test_payee_filter_like_wildcards_are_literal(c):
    assert ids(c.get("/v1/transactions", params={"payee": "50%"})) == ["t11"]
    assert ids(c.get("/v1/transactions", params={"payee": "%_"})) == []


# ------------------------------------------------------------ alias-only gold (no is_masked)
def test_missing_is_masked_is_contract_error():
    with make_client(DSN_ALIAS) as client:
        r = client.get("/v1/transactions")
        assert r.status_code == 503 and r.json()["error"]["code"] == "gold_contract_mismatch"


# ------------------------------------------------------------ errors / spec
def test_cursor_errors(c):
    cur = c.get("/v1/transactions", params={"limit": 2}).json()["pagination"]["next_cursor"]
    r = c.get("/v1/transactions", params={"limit": 2, "cursor": cur, "fund": "01"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "cursor_filter_mismatch"
    r = c.get("/v1/transactions", params={"cursor": "not-a-cursor"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_cursor"


def test_validation_errors(c):
    for params in ({"limit": 0}, {"limit": 1001}, {"date_from": "yesterday"}, {"payee": "a"}):
        r = c.get("/v1/transactions", params=params)
        assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error", params
    r = c.get("/v1/transactions", params={"amount_min": "abc"})
    assert r.status_code == 422
    r = c.get("/v1/transactions", params={"date_from": "2026-05-01", "date_to": "2026-01-01"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_parameter"
    r = c.get("/v1/transactions", params={"amount_min": "10", "amount_max": "1"})
    assert r.status_code == 400


def test_spec_served_and_valid(c):
    from openapi_spec_validator import validate

    spec = c.get("/openapi.json").json()
    validate(spec)
    assert list(spec["paths"]) == ["/v1/transactions", "/healthz", "/v1/meta"]


def test_response_matches_spec_schema(c):
    from pathlib import Path

    import jsonschema
    import yaml

    spec = yaml.safe_load((Path(__file__).parent.parent / "openapi.yaml").read_text())
    schema = {"$ref": "#/components/schemas/TransactionList", "components": spec["components"]}
    errs = list(jsonschema.Draft202012Validator(schema).iter_errors(c.get("/v1/transactions").json()))
    assert not errs, [e.message for e in errs]
    err_schema = {"$ref": "#/components/schemas/Error", "components": spec["components"]}
    errs = list(
        jsonschema.Draft202012Validator(err_schema).iter_errors(
            c.get("/v1/transactions", params={"cursor": "bad"}).json()
        )
    )
    assert not errs


# ------------------------------------------------------------ payee_type passthrough
def test_payee_type_passed_through_including_suppressed_org(c):
    rs = rows(c)
    assert rs["t12"]["is_masked"] is True and rs["t12"]["payee_type"] == "organization"
    assert rs["t02"]["payee_type"] == "individual"
    assert rs["t08"]["payee_type"] == "unknown"
    assert rs["t15"]["payee_type"] is None
    assert rs["t05"]["payee_type"] == "government"


# ------------------------------------------------------------ no ids leak on masked rows
def test_masked_rows_have_no_ids_or_linkage_keys(c):
    rs = rows(c)
    for tid in MASKED:
        x = rs[tid]
        assert set(x) == ALLOWED_FIELDS, set(x) ^ ALLOWED_FIELDS
        assert x["payee_id"] is None
        blob = str(x)
        assert "pub-" not in blob and "payee_public_id" not in blob
        for leaked in ("a-leak", "a-jane", "a-john", "a-casey", "a-supp", "a-alex", "a-blair", "p-alex", "p-blair"):
            assert leaked not in blob, (tid, leaked)
    for x in rs.values():
        assert set(x) == ALLOWED_FIELDS
        assert "payee_alias_id" not in x and "payee_public_id" not in x


# ------------------------------------------------------------ transaction_type
def test_transaction_type_field(c):
    rs = rows(c)
    assert rs["t01"]["transaction_type"] == "payment"
    assert rs["t16"]["transaction_type"] == "payroll"
    assert rs["t18"]["transaction_type"] == "journal_entry"
    assert rs["t19"]["transaction_type"] == "transfer"
    assert rs["t20"]["transaction_type"] == "refund"
    assert rs["t21"]["transaction_type"] == "other"


def test_transaction_type_filter_repeatable(c):
    assert ids(c.get("/v1/transactions", params={"transaction_type": "payroll"})) == [
        "t17",
        "t16",
        "t23",
        "t22",
        "t28",
        "t27",
        "t26",
        "t25",
        "t24",
    ]
    assert ids(c.get("/v1/transactions", params={"transaction_type": "payment"})) == PAYMENTS
    assert ids(
        c.get("/v1/transactions", params=[("transaction_type", "journal_entry"), ("transaction_type", "refund")])
    ) == ["t18", "t20"]
    assert ids(
        c.get(
            "/v1/transactions",
            params=[("transaction_type", "transfer"), ("transaction_type", "other"), ("transaction_type", "payroll")],
        )
    ) == ["t17", "t16", "t19", "t21", "t23", "t22", "t28", "t27", "t26", "t25", "t24"]


def test_transaction_type_invalid_is_422(c):
    for bad in ("Payroll", "salary", "", "payment;drop"):
        r = c.get("/v1/transactions", params={"transaction_type": bad})
        assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error", bad
    r = c.get("/v1/transactions", params=[("transaction_type", "payment"), ("transaction_type", "bogus")])
    assert r.status_code == 422


def test_transaction_type_filter_combines_with_payee_filter(c):
    # unmasked payroll gross rows are searchable by employee name; masked payroll rows are not
    assert ids(c.get("/v1/transactions", params={"payee": "payroll"})) == ["t16", "t25", "t24"]
    assert ids(c.get("/v1/transactions", params={"payee": "Alex"})) == ["t16"]
    assert ids(c.get("/v1/transactions", params={"payee": "Blair"})) == []


def test_cursor_tied_to_transaction_type_filter(c):
    cur = c.get("/v1/transactions", params={"limit": 1}).json()["pagination"]["next_cursor"]
    r = c.get("/v1/transactions", params={"limit": 1, "cursor": cur, "transaction_type": "payment"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "cursor_filter_mismatch"


# ------------------------------------------------------------ payroll masking (decision b, live)
def test_payroll_gross_rows_show_employee_name(c):
    rs = rows(c)
    for tid, name in (("t16", "Alex Payroll Gross"), ("t22", "Dana Gross Employee")):
        x = rs[tid]
        assert x["is_masked"] is False and x["payee_name"] == name, tid
        assert x["transaction_type"] == "payroll"
    # t22 has payee_type individual: payee_type masking is not applied to payroll rows
    assert rs["t22"]["payee_type"] == "individual"
    assert rs["t22"]["payee_id"] == "p-dana"


def test_payroll_deduction_and_unnamed_gross_rows_masked(c):
    rs = rows(c)
    for tid in ("t17", "t23"):
        x = rs[tid]
        assert x["is_masked"] is True and x["payee_name"] == MASK, tid
        for f in ("description", "payee_address", "payee_id"):
            assert x[f] is None, (tid, f)
        assert x["amount"] is not None and x["department_name"] == "County Manager"
    assert "Blair" not in str(rs["t17"])


# ------------------------------------------------------------ decision (a), live
def test_live_policy_masked_rows_return_check_and_invoice(c):
    assert main.MASKED_RETURN_CHECK_AND_INVOICE is True
    assert main.PAYROLL_MASKED_BY_DEFAULT is False
    assert main.PAYROLL_SKIP_PAYEE_TYPE_CHECK is True
    rs = rows(c)
    for tid in MASKED:
        assert rs[tid]["description"] is None and rs[tid]["payee_id"] is None, tid
    assert rs["t17"]["check_number"] == "PR-2" and rs["t17"]["invoice_number"] == "INV-17"


# ------------------------------------------------------------ gold without transaction_type (today)
def test_gold_without_transaction_type_defaults_to_payment():
    with make_client(DSN_NOTYPE) as client:
        rs = rows(client)
        assert list(rs) == ALL
        assert {x["transaction_type"] for x in rs.values()} == {"payment"}
        assert ids(client.get("/v1/transactions", params={"transaction_type": "payment"})) == ALL
        assert ids(client.get("/v1/transactions", params={"transaction_type": "payroll"})) == []
        r = client.get("/v1/transactions", params={"transaction_type": "bogus"})
        assert r.status_code == 422


# ------------------------------------------------------------ payroll_component
def test_payroll_component_returned(c):
    rs = rows(c)
    assert rs["t16"]["payroll_component"] == "gross" and rs["t22"]["payroll_component"] == "gross"
    assert rs["t17"]["payroll_component"] == "deduction"
    assert rs["t01"]["payroll_component"] is None


# ------------------------------------------------------------ only gold.transaction_public
def test_reads_only_transaction_public(c):
    assert main.GOLD_RELATION == "gold.transaction_public"
    assert not hasattr(main, "GOLD_TABLES")
    assert ids(c.get("/v1/transactions")) == ALL


# ------------------------------------------------------------ second payroll check
def test_aggregate_payroll_rows_stay_unmasked(c):
    rs = rows(c)
    for tid in ("t24", "t25"):  # t24 component null, t25 benefit: exception still applies
        x = rs[tid]
        assert x["is_masked"] is False and x["payee_name"] == "Payroll", tid
        assert x["payee_type"] == "aggregate"
    assert ids(c.get("/v1/transactions", params={"payee": "Payroll"})) == ["t16", "t25", "t24"] or set(
        ids(c.get("/v1/transactions", params={"payee": "Payroll"}))
    ) >= {"t24", "t25"}


def test_deduction_gold_left_unmasked_is_masked_by_api(c):
    x = rows(c)["t26"]
    assert x["payroll_component"] == "deduction"
    assert x["is_masked"] is True and x["payee_name"] == MASK
    for f in ("description", "payee_address", "payee_id"):
        assert x[f] is None, f
    blob = str(x)
    for leaked in ("Erin", "p-erin", "a-erin", "26 Pay St", "pub-t26"):
        assert leaked not in blob, leaked
    assert ids(c.get("/v1/transactions", params={"payee": "Erin"})) == []


def test_null_component_payroll_row_is_masked(c):
    x = rows(c)["t27"]
    assert x["payroll_component"] is None and x["transaction_type"] == "payroll"
    assert x["is_masked"] is True and x["payee_name"] == MASK
    assert x["payee_id"] is None and "Finn" not in str(x)


def test_gold_is_masked_wins_over_aggregate_exception(c):
    x = rows(c)["t28"]
    assert x["payee_type"] == "aggregate"
    assert x["is_masked"] is True and x["payee_name"] == MASK


def test_second_payroll_check_is_a_named_policy():
    assert main.PAYROLL_MASK_NON_GROSS_COMPONENT is True


# ------------------------------------------------------------ sensitive context (round 3)
def test_sensitive_context_nulls_description_even_when_unmasked(c):
    rs = rows(c)
    assert rs["t06"]["is_masked"] is False and rs["t06"]["is_sensitive_context"] is True
    assert rs["t06"]["description"] is None  # gold left 'Refund'; API nulls it
    assert rs["t06"]["payee_name"] == "Example Office Supply Co"
    assert rs["t04"]["is_sensitive_context"] is True and rs["t04"]["description"] is None
    assert rs["t01"]["is_sensitive_context"] is False and rs["t01"]["description"] == "Toner cartridges"

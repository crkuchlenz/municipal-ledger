"""OpenAPI / docs, health and metadata endpoints, and the shared masking guard (gold contract v1)."""

import json
import os
from pathlib import Path

import app.main as main
import psycopg
import pytest
import yaml
from app import masking
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate

API_DIR = Path(__file__).resolve().parent.parent
DSN = os.environ.get("ML_API_DSN", "postgresql://ml_api_ro:local-test-only@127.0.0.1:55433/ml_api_test")
ADMIN_DSN = os.environ.get("ML_API_ADMIN_DSN", "postgresql://postgres@127.0.0.1:55433/ml_api_test")
SPEC = yaml.safe_load((API_DIR / "openapi.yaml").read_text())
CONTRACT = json.loads((API_DIR / "gold_contract_v1.json").read_text())

GOLD_V1 = [
    "transaction_id",
    "government_unit_id",
    "government_unit_name",
    "government_unit_type",
    "transaction_type",
    "payroll_component",
    "transaction_date",
    "fiscal_year",
    "fiscal_period",
    "payee_name",
    "payee_type",
    "is_masked",
    "payee_id",
    "payee_alias_id",
    "payee_address",
    "amount",
    "currency",
    "fund_code",
    "fund_name",
    "department_code",
    "department_name",
    "account_code",
    "account_name",
    "ucoa_code",
    "check_number",
    "payment_method",
    "description",
    "is_sensitive_context",
    "invoice_number",
    "source_channel",
    "source_document_id",
    "source_url",
    "dq_flags",
]


@pytest.fixture()
def c():
    os.environ["ML_API_DSN"] = DSN
    main.app.state.cols = None
    with TestClient(main.app, raise_server_exceptions=False) as client:
        yield client


def _validator(name):
    schema = dict(SPEC["components"]["schemas"][name])
    schema["components"] = SPEC["components"]
    return Draft202012Validator(schema)


# ------------------------------------------------------------ contract
def test_gold_contract_v1_has_33_columns_and_no_alias():
    names = [col["name"] for col in CONTRACT["columns"]]
    assert names == GOLD_V1 and len(names) == 33
    assert main.GOLD_CONTRACT_COLUMNS == GOLD_V1
    assert "payee_is_masked" not in names
    assert CONTRACT["external_projection"]["parquet"]["column_count"] == 32
    assert "payee_alias_id" not in CONTRACT["external_projection"]["parquet"]["columns"]
    assert CONTRACT["payee_alias_id_decision"]["decision"] == "omit"
    comps = next(col for col in CONTRACT["columns"] if col["name"] == "payroll_component")["allowed_values"]
    assert "garnishment" in comps and "other" in comps
    amount = next(col for col in CONTRACT["columns"] if col["name"] == "amount")
    assert amount["parquet_type"] == "decimal128(14,2)"


def test_fixture_matches_gold_contract_v1():
    with psycopg.connect(ADMIN_DSN) as conn:
        cols = [
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'gold' AND table_name = 'transaction_public'"
            ).fetchall()
        ]
    assert sorted(cols) == sorted(GOLD_V1)


def test_api_source_never_mentions_removed_alias():
    for path in [API_DIR / "app" / "main.py", API_DIR / "app" / "masking.py", API_DIR / "export_parquet.py"]:
        assert "payee_is_masked" not in path.read_text(), path


# ------------------------------------------------------------ docs
def test_openapi_yaml_is_valid():
    validate(SPEC)


def test_openapi_json_matches_yaml(c):
    r = c.get("/openapi.json")
    assert r.status_code == 200
    served = r.json()
    validate(served)
    assert served == SPEC
    assert set(served["paths"]) == {"/v1/transactions", "/healthz", "/v1/meta"}


def test_swagger_and_redoc_pages(c):
    docs = c.get("/docs")
    redoc = c.get("/redoc")
    assert docs.status_code == 200 and "swagger-ui" in docs.text
    assert redoc.status_code == 200 and "redoc" in redoc.text.lower()
    for r in (docs, redoc):
        assert r.headers["X-Request-Id"]


def test_openapi_documents_guides_masking_and_parquet():
    desc = SPEC["info"]["description"]
    for needle in [
        "## Filtering",
        "## Pagination",
        "## Privacy and masking",
        "## Bulk Parquet downloads",
        "garnishment",
        "manifest.json",
        "/redoc",
    ]:
        assert needle in desc, needle
    enum = SPEC["components"]["schemas"]["Transaction"]["properties"]["payroll_component"]["enum"]
    assert "garnishment" in enum and "other" in enum
    assert "payee_is_masked" not in json.dumps(SPEC)


def test_documented_example_matches_transaction_schema():
    example = SPEC["paths"]["/v1/transactions"]["get"]["responses"]["200"]["content"]["application/json"]["examples"][
        "sample"
    ]["value"]
    _validator("TransactionList").validate(example)
    assert example["data"][1]["payee_name"] == "Private individual"


# ------------------------------------------------------------ health / meta
def test_healthz_ok(c):
    r = c.get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok", "database": "ok"}
    _validator("Health").validate(r.json())
    assert r.headers["X-Request-Id"]


def test_healthz_without_dsn_is_503(monkeypatch):
    monkeypatch.delenv("ML_API_DSN", raising=False)
    with TestClient(main.app, raise_server_exceptions=False) as client:
        r = client.get("/healthz")
    assert r.status_code == 503 and r.json()["database"] == "not_configured"
    assert r.headers["Retry-After"] == "30"


def test_meta(c):
    r = c.get("/v1/meta")
    assert r.status_code == 200
    body = r.json()
    _validator("Meta").validate(body)
    assert body["contract_version"] == "1" and body["gold_status"] == "ok"
    assert body["gold_contract_columns_missing"] == []
    assert body["never_returned"] == ["payee_alias_id", "fiscal_period"]
    assert "garnishment" in body["payroll_components"] and "other" in body["payroll_components"]
    assert body["docs"] == {"swagger_ui": "/docs", "redoc": "/redoc", "openapi": "/openapi.json"}
    assert "payee_alias_id" not in body["response_fields"]
    assert "postgresql://" not in r.text


def test_meta_reports_export_manifest(c, tmp_path, monkeypatch):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "exported_at": "2026-12-29T03:00:00Z",
                "row_count": 28,
                "amount_sum": "1.00",
                "partitions": [{"fiscal_year": 2025}, {"fiscal_year": 2026}],
            }
        )
    )
    monkeypatch.setattr(main, "EXPORT_MANIFEST_PATH", manifest)
    body = c.get("/v1/meta").json()["bulk_export"]
    assert body["available"] is True and body["row_count"] == 28 and body["fiscal_years"] == [2025, 2026]


def test_random_page_cost_comes_from_role_setting(c):
    assert "random_page_cost" not in main.__dict__.get("POOL_OPTIONS", "")
    with main.app.state.pool.connection() as conn:
        assert conn.execute("SHOW random_page_cost").fetchone()["random_page_cost"] == "1.1"
        src = conn.execute("SELECT source FROM pg_settings WHERE name = 'random_page_cost'").fetchone()["source"]
    assert src != "client"  # role default from RC-05 init, not a per-session SET


# ------------------------------------------------------------ masking guard
def _row(**kw):
    base = {
        "transaction_type": "payment",
        "payroll_component": None,
        "payee_name": "Some Person",
        "payee_type": "organization",
        "is_masked": False,
        "payee_id": "p1",
        "payee_address": "1 St",
        "description": "desc",
        "is_sensitive_context": False,
    }
    base.update(kw)
    return base


@pytest.mark.parametrize(
    "component",
    [
        "deduction",
        "benefit",
        "garnishment",
        "employer_contribution",
        "net",
        "other",
        "unknown",
        None,
        "GARNISHMENT",
        "something_new",
    ],
)
def test_payroll_non_gross_components_masked_even_if_gold_did_not(component):
    row = _row(transaction_type="payroll", payroll_component=component, payee_type="individual")
    out = masking.mask_row(row)
    assert out["is_masked"] is True and out["payee_name"] == "Private individual"
    assert out["payee_id"] is None and out["description"] is None and out["payee_address"] is None
    assert masking.masking_violations(out) == []


@pytest.mark.parametrize("component", ["garnishment", "other"])
def test_payroll_aggregate_exception_for_garnishment_and_other(component):
    row = _row(transaction_type="payroll", payroll_component=component, payee_type="aggregate", payee_name="Payroll")
    assert masking.mask_row(row)["is_masked"] is False
    row["is_masked"] = True
    assert masking.mask_row(row)["is_masked"] is True


def test_named_gross_payroll_shown():
    row = _row(transaction_type="payroll", payroll_component="gross", payee_type="individual")
    assert masking.mask_row(row)["is_masked"] is False


@pytest.mark.parametrize("ptype", ["individual", "unknown", None, "vendor", "person"])
def test_non_payroll_fails_closed(ptype):
    assert masking.mask_row(_row(payee_type=ptype))["is_masked"] is True


@pytest.mark.parametrize("ptype", ["organization", "government", "aggregate"])
def test_non_payroll_public_types_shown(ptype):
    assert masking.mask_row(_row(payee_type=ptype))["is_masked"] is False


def test_null_is_masked_fails_closed():
    assert masking.mask_row(_row(is_masked=None))["is_masked"] is True


def test_sensitive_context_nulls_description():
    assert masking.mask_row(_row(is_sensitive_context=True))["description"] is None


def test_sql_and_python_masking_agree_dict():
    expr = masking.masked_sql(set(GOLD_V1))
    with psycopg.connect(ADMIN_DSN, row_factory=psycopg.rows.dict_row) as conn:
        rows = conn.execute(
            f"SELECT *, {expr} AS second_layer FROM gold.transaction_public",
            {"masked_name": masking.MASKED_PAYEE_NAME},
        ).fetchall()
    assert len(rows) >= 28
    for row in rows:
        assert bool(row["second_layer"]) == masking.is_masked_row(row), row["transaction_id"]


def test_api_responses_pass_masking_guard(c):
    data = c.get("/v1/transactions", params={"limit": 1000}).json()["data"]
    assert data
    for x in data:
        flat = dict(x)
        flat["transaction_type"] = x["transaction_type"]
        assert "payee_alias_id" not in x
        assert masking.masking_violations(x) == [], x["transaction_id"]

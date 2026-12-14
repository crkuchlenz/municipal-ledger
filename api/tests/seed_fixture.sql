-- Scratch fixture for local API testing on the box only.
-- gold.transaction_public follows ML Analytics Engineering's dbt model
-- dbt/models/gold/transaction_public.sql (Dec 13 2026, 21:58 CT); gold.payment_public is its
-- deprecated alias view. Text ids, is_masked plus the deprecated alias payee_is_masked,
-- transaction_type, and payee_public_id (DQ proposal, never returned by the API).
-- Some rows deliberately simulate gold FAILING to mask, to test the API's second layer.
DROP DATABASE IF EXISTS ml_api_alias;
DROP DATABASE IF EXISTS ml_api_notype;
DROP DATABASE IF EXISTS ml_api_oldname;
DROP SCHEMA IF EXISTS gold CASCADE;
DROP ROLE IF EXISTS ml_api_ro;
CREATE ROLE ml_api_ro LOGIN PASSWORD 'local-test-only';
--
-- PostgreSQL database dump
--


-- Dumped from database version 17.12 (Debian 17.12-0+deb13u1)
-- Dumped by pg_dump version 17.12 (Debian 17.12-0+deb13u1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: gold; Type: SCHEMA; Schema: -; Owner: box
--

CREATE SCHEMA gold;


ALTER SCHEMA gold OWNER TO box;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: payment_public; Type: TABLE; Schema: gold; Owner: box
--

CREATE TABLE gold.transaction_public (
    transaction_id text NOT NULL,
    government_unit_id text NOT NULL,
    government_unit_name text NOT NULL,
    government_unit_type text,
    transaction_date date,
    fiscal_year integer,
    payee_name text NOT NULL,
    payee_type text,
    is_masked boolean NOT NULL,
    payee_is_masked boolean,
    payee_id text,
    payee_alias_id text,
    payee_address text,
    amount numeric(14,2),
    currency text DEFAULT 'USD'::text NOT NULL,
    fund_code text,
    fund_name text,
    department_code text,
    department_name text,
    account_code text,
    account_name text,
    ucoa_code text,
    check_number text,
    payment_method text,
    description text,
    invoice_number text,
    source_channel text,
    source_document_id text,
    source_url text,
    dq_flags text[],
    transaction_type text,
    payee_public_id text
);


ALTER TABLE gold.transaction_public OWNER TO box;

--
-- Data for Name: payment_public; Type: TABLE DATA; Schema: gold; Owner: box
--

INSERT INTO gold.transaction_public VALUES ('t01', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-14', 2026, 'Example Office Supply Co', 'organization', false, false, 'p-office', 'a-office', '1 Supply Way', 2450.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6201', 'Office Supplies', NULL, '100234', 'check', 'Toner cartridges', 'INV-1', 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t01');
INSERT INTO gold.transaction_public VALUES ('t02', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-14', 2026, 'Private individual', 'individual', true, true, 'p-leak-2', 'a-leak-2', '2 Hidden St', 180.00, 'USD', '01', 'General Fund', '3400', 'Human Services', '6300', 'Client Assistance', NULL, '100290', NULL, 'Assistance payment', 'INV-2', 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t02');
INSERT INTO gold.transaction_public VALUES ('t03', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-13', 2026, 'Jane Q Sample', 'individual', false, false, 'p-jane', 'a-jane', '3 Jane Ave', 95.50, 'USD', '01', 'General Fund', '3400', 'Human Services', '6300', 'Client Assistance', NULL, '100291', NULL, 'Jane reimbursement', 'INV-3', 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t03');
INSERT INTO gold.transaction_public VALUES ('t04', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-12', 2026, 'North Star Paving LLC', 'organization', false, false, 'p-nsp', 'a-nsp', NULL, 125000.00, 'USD', '10', 'Road and Bridge', '4100', 'Public Works', '6400', 'Construction', NULL, '100235', 'check', 'Overlay project', 'INV-4', 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t04');
INSERT INTO gold.transaction_public VALUES ('t05', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-12', 2026, 'City of Saint Paul', 'government', false, false, 'p-stp', 'a-stp', NULL, 8000.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6900', 'Intergovernmental', NULL, NULL, 'ach', NULL, NULL, 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t05');
INSERT INTO gold.transaction_public VALUES ('t06', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-10', 2026, 'Example Office Supply Co', 'organization', false, false, 'p-office', 'a-office', NULL, -120.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6201', 'Office Supplies', NULL, '100200', 'check', 'Refund', NULL, 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t06');
INSERT INTO gold.transaction_public VALUES ('t07', 'mn-sample-county', 'Sample County', 'county', '2026-02-01', 2026, 'Lakeside Electric', 'organization', false, false, 'p-lake', 'a-lake', NULL, 3100.25, 'USD', '01', 'General Fund', NULL, NULL, NULL, NULL, NULL, '501', 'check', NULL, NULL, 'csv_export', 'doc-9', NULL, NULL, 'payment', 'pub-t07');
INSERT INTO gold.transaction_public VALUES ('t08', 'mn-sample-county', 'Sample County', 'county', '2026-02-01', 2026, 'John Doe Placeholder', 'unknown', false, false, 'p-john', 'a-john', '8 Doe Rd', 60.00, 'USD', '01', 'General Fund', NULL, NULL, NULL, NULL, NULL, '502', 'check', 'John Doe refund', 'INV-8', 'csv_export', 'doc-9', NULL, NULL, 'payment', 'pub-t08');
INSERT INTO gold.transaction_public VALUES ('t09', 'mn-sample-county', 'Sample County', 'county', NULL, 2026, 'Lakeside Electric', 'organization', false, false, 'p-lake', 'a-lake', NULL, 42.00, 'USD', '01', 'General Fund', NULL, NULL, NULL, NULL, NULL, NULL, NULL, 'Undated row', NULL, 'csv_export', 'doc-9', NULL, NULL, 'payment', 'pub-t09');
INSERT INTO gold.transaction_public VALUES ('t10', 'mn-sample-county', 'Sample County', 'county', NULL, 2026, 'North Star Paving LLC', 'organization', false, false, 'p-nsp', 'a-nsp', NULL, 15.00, 'USD', '10', 'Road and Bridge', NULL, NULL, NULL, NULL, NULL, NULL, NULL, 'Undated row', NULL, 'csv_export', 'doc-9', NULL, NULL, 'payment', 'pub-t10');
INSERT INTO gold.transaction_public VALUES ('t11', 'mn-ramsey-county', 'Ramsey County', 'county', '2025-12-30', 2025, '50% Discount Janitorial', 'organization', false, false, 'p-50', 'a-50', NULL, 700.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6202', 'Cleaning', NULL, NULL, NULL, NULL, NULL, 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t11');
INSERT INTO gold.transaction_public VALUES ('t12', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-11', 2026, 'Private individual', 'organization', true, true, 'p-supp', 'a-supp', '12 Supp Rd', 75.00, 'USD', '01', 'General Fund', '3400', 'Human Services', '6300', 'Client Assistance', NULL, '100293', NULL, 'Suppressed item', 'INV-12', 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t12');
INSERT INTO gold.transaction_public VALUES ('t13', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-09', 2026, 'Richard Alias Only', 'organization', false, true, 'p-rich', 'a-rich', '13 Alias Ct', 33.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6201', 'Office Supplies', NULL, '100294', NULL, 'Alias flag item', 'INV-13', 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t13');
INSERT INTO gold.transaction_public VALUES ('t14', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-08', 2026, 'Lakeside Electric', 'organization', false, false, 'p-lake', 'a-lake', NULL, NULL, 'USD', '01', 'General Fund', '1200', 'County Manager', '6201', 'Office Supplies', NULL, NULL, NULL, NULL, NULL, 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t14');
INSERT INTO gold.transaction_public VALUES ('t15', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-07', 2026, 'Casey Nulltype', NULL, false, false, 'p-casey', 'a-casey', '15 Null Rd', 21.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6201', 'Office Supplies', NULL, '100295', NULL, 'Casey item', 'INV-15', 'portal', '4htu-nawa', NULL, NULL, 'payment', 'pub-t15');
INSERT INTO gold.transaction_public VALUES ('t16', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-06', 2026, 'Alex Payroll Gross', 'organization', false, false, 'p-alex', 'a-alex', '16 Pay St', 3200.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6100', 'Salaries', NULL, 'PR-1', 'Payroll', 'Gross pay Alex', 'INV-16', 'portal', '4htu-nawa', NULL, NULL, 'payroll', 'pub-t16');
INSERT INTO gold.transaction_public VALUES ('t17', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-06', 2026, 'Private individual', 'unknown', true, true, 'p-blair', 'a-blair', '17 Pay St', -210.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6101', 'Deductions', NULL, 'PR-2', 'Payroll', 'Deduction Blair', 'INV-17', 'portal', '4htu-nawa', NULL, NULL, 'payroll', 'pub-t17');
INSERT INTO gold.transaction_public VALUES ('t18', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-05', 2026, 'Journal Entry', 'organization', false, false, 'p-je', 'a-je', NULL, 500.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6900', 'Intergovernmental', NULL, 'JE-1', 'Journal Entry', 'Allocation', NULL, 'portal', '4htu-nawa', NULL, NULL, 'journal_entry', 'pub-t18');
INSERT INTO gold.transaction_public VALUES ('t19', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-04', 2026, 'Ramsey County', 'government', false, false, 'p-rc', 'a-rc', NULL, 1000.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6900', 'Intergovernmental', NULL, NULL, NULL, 'Transfer', NULL, 'portal', '4htu-nawa', NULL, NULL, 'transfer', 'pub-t19');
INSERT INTO gold.transaction_public VALUES ('t20', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-03', 2026, 'Example Office Supply Co', 'organization', false, false, 'p-office', 'a-office', NULL, -45.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6201', 'Office Supplies', NULL, NULL, NULL, 'Refund', NULL, 'portal', '4htu-nawa', NULL, NULL, 'refund', 'pub-t20');
INSERT INTO gold.transaction_public VALUES ('t21', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-02', 2026, 'North Star Paving LLC', 'organization', false, false, 'p-nsp', 'a-nsp', NULL, 12.00, 'USD', '10', 'Road and Bridge', '4100', 'Public Works', '6400', 'Construction', NULL, NULL, NULL, 'Other', NULL, 'portal', '4htu-nawa', NULL, NULL, 'other', 'pub-t21');


--
-- Name: payment_public transaction_public_pkey; Type: CONSTRAINT; Schema: gold; Owner: box
--

-- payroll gross row, employee named, payee_type individual: gold leaves it unmasked -> visible
INSERT INTO gold.transaction_public VALUES ('t22', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-01', 2026, 'Dana Gross Employee', 'individual', false, false, 'p-dana', 'a-dana', '22 Pay St', 2900.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6100', 'Salaries', NULL, 'PR-3', 'Payroll', 'Gross pay Dana', 'INV-22', 'portal', '4htu-nawa', NULL, NULL, 'payroll', 'pub-t22');
-- payroll gross row from a source that does not name the employee (Ramsey 'Payroll'): gold masks it
INSERT INTO gold.transaction_public VALUES ('t23', 'mn-ramsey-county', 'Ramsey County', 'county', '2026-03-01', 2026, 'Private individual', 'unknown', true, true, NULL, NULL, NULL, 2800.00, 'USD', '01', 'General Fund', '1200', 'County Manager', '6100', 'Salaries', NULL, 'PR-4', 'Payroll', NULL, 'INV-23', 'portal', '4htu-nawa', NULL, NULL, 'payroll', NULL);
ALTER TABLE ONLY gold.transaction_public
    ADD CONSTRAINT transaction_public_pkey PRIMARY KEY (transaction_id);


--
-- Name: transaction_public_transaction_date_transaction_id_idx; Type: INDEX; Schema: gold; Owner: box
--

CREATE INDEX transaction_public_transaction_date_transaction_id_idx ON gold.transaction_public USING btree (transaction_date DESC, transaction_id DESC);


--
-- Name: SCHEMA gold; Type: ACL; Schema: -; Owner: box
--

GRANT USAGE ON SCHEMA gold TO ml_api_ro;


--
-- Name: TABLE payment_public; Type: ACL; Schema: gold; Owner: box
--

-- payroll_component (gold.transaction_public, round 2)
ALTER TABLE gold.transaction_public ADD COLUMN payroll_component text;
UPDATE gold.transaction_public SET payroll_component = CASE transaction_id
  WHEN 't16' THEN 'gross' WHEN 't22' THEN 'gross' WHEN 't23' THEN 'gross' WHEN 't17' THEN 'deduction' END;

-- deprecated alias, as in dbt since Dec 13 2026 21:58 CT
CREATE VIEW gold.payment_public AS SELECT * FROM gold.transaction_public;
GRANT SELECT ON TABLE gold.transaction_public, gold.payment_public TO ml_api_ro;


--
-- PostgreSQL database dump complete
--




REVOKE ALL ON SCHEMA gold FROM PUBLIC;
GRANT USAGE ON SCHEMA gold TO ml_api_ro;
-- database that only has the deprecated alias name
DROP DATABASE IF EXISTS ml_api_oldname;
CREATE DATABASE ml_api_oldname TEMPLATE ml_api_test;
\connect ml_api_oldname
DROP VIEW gold.payment_public;
ALTER TABLE gold.transaction_public RENAME TO payment_public;

# Seed list sources for payee classification (DRAFT, Dec 13 2026)

Owner: ML Data Quality & Governance (owns classification rules and seed lists, per ML Data). ML Analytics Engineering loads these as dbt seeds.
Research only: **no bulk data was loaded into the project, nothing was signed up for, nothing was bought.** Two small public files (Census government units listing, OSA special district data) were opened on the box only to read column headers and MN row counts.
URLs checked Dec 13, 2026. sos.mn.gov and education.mn.gov HTML pages returned a bot-check page to automated fetches; the SOS request forms (PDFs) were readable.

## Seed files and columns
| Seed | Columns | Purpose |
|---|---|---|
| `government_entity_list` | `name_norm, unit_type, source, source_id, county, source_note` | exact-match government payees (step 2) |
| `known_vendor_list` | `name_norm, entity_type, source, source_id, reviewed_by, reviewed_at, source_note` | curated organizations (step 3) |
| `sensitive_context_keywords` | `keyword, note` | force mask (step 1) |
| `payee_privacy_override` | `payee_alias_id, decision, reason, reviewed_by, reviewed_at, is_active` | manual decisions |

A match against a list only ever **unmasks** when the match is exact on the normalized name and the list entry was reviewed. Fuzzy matches go to review, not auto-unmask.

## 1. Minnesota government units -> `government_entity_list`

| Source | URL (checked) | Covers | Format | Refresh | License / terms | Maps to |
|---|---|---|---|---|---|---|
| MN Geospatial Commons: City, Township, and Unorganized Territory in Minnesota (MnDOT/MnGeo) | https://gis.data.mn.gov/ (item 0624c76a48fb4c6083fe0b81628c228a); service https://webgis.dot.state.mn.us/65agsf1/rest/services/sdw_govnt/CITY_TOWNSHIP_UNORG_TERR/FeatureServer | cities, townships, unorganized territories; 2,744 features | ArcGIS Feature Service (query as JSON/GeoJSON); download formats on item page | item modified 2026-08-06; cadence not stated | "right to use it for any purpose"; pass on limitation/warranty info when redistributing | FEATURE_NAME -> name_norm (append " CITY"/" TOWNSHIP" variants); CTU_CLASS -> unit_type; GNIS_FEATURE_ID -> source_id; COUNTY_NAME -> county |
| MN Geospatial Commons: Minnesota Counties (MnGeo) | service https://enterprise.gisdata.mn.gov/aghost/rest/services/us_mn_state_mngeo/bdry_counties_minnesota/FeatureServer (item 63d288e50e8f4ab5ad4cc5a752b690b4) | 87 counties | ArcGIS Feature Service | item modified 2026-09-18 | general reference | co_name -> name_norm ("X COUNTY"); co_fips -> source_id |
| MN Geospatial Commons / MDE: School District Boundaries, Minnesota, SY2025-26 | service https://enterprise.gisdata.mn.gov/aghost/rest/services/us_mn_state_mde/bdry_school_district_boundaries/FeatureServer (item 796cba407b014bfcae4d5f0050dd4c68) | 329 school districts | ArcGIS Feature Service | yearly school-year file (SY2025-26) | "right to use them for any purpose" | prefname / shortname -> name_norm; sdnumber + sdtype -> source_id; unit_type school_district |
| MDE Organization Reference Glossary (MDE-ORG) | https://pub.education.mn.gov/MdeOrgView/ | districts, charter schools, other education orgs | web search tool | not verified | not verified | name -> name_norm. **Not verified:** page returned a bot check. |
| MN Geospatial Commons / BWSR: Watershed Management Districts and Organizations | service https://enterprise.gisdata.mn.gov/aghost/rest/services/us_mn_state_bwsr/bdry_watershed_mgmt_dist_orgs/FeatureServer (item 099d61e5630a4d3d90f653ccc5f0db6b) | watershed districts (WD), watershed management orgs (WMO), county (COU); 64 features | ArcGIS Feature Service | item modified 2026-09-23 | general planning use | name -> name_norm; type -> unit_type special_district |
| Office of the State Auditor: Special District Finances data | https://www.osa.state.mn.us/forms-deadlines/forms-reports-and-data/special-districts/ (2023 file: /media/jh2p43s2/sdred_data_23.xlsx) | special districts that report to OSA (HRAs, SWCDs, watershed districts, collaboratives, etc.) | XLSX, sheets Governmental Funds / Enterprise Funds / Indebtedness / Fund Balance | annual (latest listed 2023) | public government data; terms not stated | "Entity Name" -> name_norm; "Entity Type" -> unit_type special_district |
| OSA town finances data | https://www.osa.state.mn.us/forms-deadlines/forms-reports-and-data/towns/ | towns that report | XLSX | annual | public government data | cross-check for townships |
| US Census Bureau: 2022 Census of Governments, Government Units Listing | https://www.census.gov/programs-surveys/gus/data/orgpublicusefiles.html ; file https://www2.census.gov/programs-surveys/gus/datasets/2022/govt_units_2022.ZIP | MN: 87 counties, 854 municipal, 1,782 township, 330 school districts, 593 special districts | ZIP with XLSX (tabs General Purpose, Special District, School District, DEP School Dist) | every 5 years (2022 latest) | US federal public data | UNIT_NAME -> name_norm (Census style "COUNTY OF X", "MCGREGOR IND SCH DIST 4"; needs variant generation); UNIT_TYPE / FUNCTION_NAME -> unit_type; CENSUS_ID_PID6 -> source_id; COUNTY_AREA_NAME -> county |

Recommendation: build `government_entity_list` from the MN Geospatial Commons layers (cities/townships, counties, school districts, watershed districts) plus OSA special district data, and use the Census listing as a cross-check, especially for special districts. Generate name variants (e.g. "CITY OF X", "X", "TOWN OF X") in a staging step.

## 2. Business entities -> `known_vendor_list`

| Source | URL (checked) | Format | Refresh | Cost / terms | Maps to |
|---|---|---|---|---|---|
| MN Secretary of State bulk business data (commercial) | https://www.sos.mn.gov/media/5124/bulkrequestcorp_commercialusers.pdf | CSV in ZIP: master data, filing data, filing party and address data | file created at beginning of each month; one-time set | **PAID: $710** per order; signed license agreement required | business name -> name_norm |
| MN SOS bulk business data at no charge (news media, journalists, researchers, non-commercial use) | https://sos.mn.gov/media/5123/bulkrequestcorp_non-paying.pdf | same CSV/ZIP | monthly file; one-time set | no charge if eligible; requester certifies eligibility; **"will not sell or publish the entirety of, or any substantial portion of, the database"**; request by email to business.services@state.mn.us or on paper | business name -> name_norm |

Flags:
- **Paid source:** the commercial order costs $710. Charles has not approved spending.
- **No-charge route needs a request form** signed by a person, and has a no-republishing condition. Whether internal use for matching (not republishing the list) fits "non-commercial" and that condition needs Charles's decision and possibly attorney review. Nothing was requested.
- Recommendation for the PoC: don't use SOS bulk. Build `known_vendor_list` by reviewing the most frequent payees per county and recording reviewer + date.

## 3. Federal / nonprofit -> `known_vendor_list` (supporting)
| Source | URL (checked) | Format | Refresh | Terms | Maps to |
|---|---|---|---|---|---|
| IRS Exempt Organizations Business Master File Extract, Minnesota | https://www.irs.gov/charities-non-profits/exempt-organizations-business-master-file-extract-eo-bmf ; file https://www.irs.gov/pub/irs-soi/eo_mn.csv | CSV; columns EIN, NAME, ICO, STREET, CITY, STATE, ZIP, ... | IRS page shows posting date 12/08/2026 (periodic) | US federal public data | NAME -> name_norm; EIN -> source_id; entity_type nonprofit |

Caveat: EO BMF includes small nonprofits and associations; a name match is still reviewed before unmasking. Do not publish EINs from gold without review.

## 4. `sensitive_context_keywords`: rationale
Hand-maintained by DQ, not from an external dataset. Keywords mark payments likely made to private individuals or tied to data classified not-public:
- welfare / benefit programs (ASSISTANCE, WELFARE, MFIP, GENERAL ASSISTANCE, MEDICAL ASSISTANCE, FOSTER, CHILD CARE ASSISTANCE, CHILD SUPPORT, HOUSING ASSISTANCE, RENTAL ASSISTANCE, EMERGENCY ASSISTANCE, CLIENT): welfare data on individuals are private (Minn. Stat. 13.46 subd. 2).
- payments often made to individuals (REFUND, JURY, RESTITUTION).
- employee pay (PAYROLL, EXPENSE REIMBURSEMENT, MILEAGE): payroll rows are instead classified by `transaction_type`/`pay_component` (gross shows name; others masked).
Attorney review applies to any classification conclusion.

## 5. `payee_privacy_override`
Internal review log; no external source.

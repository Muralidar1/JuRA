-- Phase 1: Reviewed Consumer Protection Corpus Seed & Source Register Entries
-- Note: Unknown or unverified dates are intentionally left NULL (never fabricated).

-- 1. Instruments
INSERT INTO instruments (
    id, code, title, short_title, instrument_type, jurisdiction,
    enacted_date, commencement_date, repeal_date, legal_status, verification_status,
    created_at, updated_at
) VALUES
(
    '11111111-1111-4111-8111-111111111001',
    'CPA_1986',
    'The Consumer Protection Act, 1986',
    'CPA 1986',
    'ACT',
    'INDIA_CENTRAL',
    '1986-12-24',
    NULL,
    '2020-07-20',
    'REPEALED',
    'VERIFIED',
    NOW(),
    NOW()
),
(
    '11111111-1111-4111-8111-111111111002',
    'CPA_2019',
    'The Consumer Protection Act, 2019',
    'CPA 2019',
    'ACT',
    'INDIA_CENTRAL',
    '2019-08-09',
    '2020-07-20',
    NULL,
    'IN_FORCE',
    'VERIFIED',
    NOW(),
    NOW()
),
(
    '11111111-1111-4111-8111-111111111003',
    'CP_JURISDICTION_RULES_2021',
    'Consumer Protection (Jurisdiction of the District Commission, the State Commission and the National Commission) Rules, 2021',
    'CP Jurisdiction Rules 2021',
    'RULES',
    'INDIA_CENTRAL',
    '2021-12-30',
    '2021-12-30',
    NULL,
    'IN_FORCE',
    'VERIFIED',
    NOW(),
    NOW()
),
(
    '11111111-1111-4111-8111-111111111004',
    'JUDGMENT_NEENA_ANEJA_2021',
    'Neena Aneja & Anr. v. Jai Prakash Associates Ltd.',
    'Neena Aneja (SC 2021)',
    'JUDGMENT',
    'INDIA_CENTRAL',
    '2021-03-16',
    '2021-03-16',
    NULL,
    'IN_FORCE',
    'VERIFIED',
    NOW(),
    NOW()
)
ON CONFLICT (id) DO NOTHING;

-- 2. Source Documents (Source Register)
INSERT INTO source_documents (
    id, source_code, instrument_id, document_title, document_type,
    issuing_authority, official_source_url, local_file_path,
    publication_date, commencement_date, version_status, verification_status,
    reviewer_notes, checksum_sha256, created_at, updated_at
) VALUES
(
    '22222222-2222-4222-8222-222222222001',
    'SRC-CPA-1986-INDIACODE',
    '11111111-1111-4111-8111-111111111001',
    'The Consumer Protection Act, 1986 (Act No. 68 of 1986)',
    'STATUTE_PDF',
    'Ministry of Law and Justice (Legislative Department), Government of India',
    'https://www.indiacode.nic.in/',
    NULL,
    '1986-12-24',
    NULL,
    'REPEALED',
    'VERIFIED',
    'Repealed by Section 107 of the Consumer Protection Act, 2019 w.e.f. 2020-07-20. Chapter-wise 1987 commencement dates not yet individually verified in this register.',
    NULL,
    NOW(),
    NOW()
),
(
    '22222222-2222-4222-8222-222222222002',
    'SRC-CPA-2019-GAZETTE',
    '11111111-1111-4111-8111-111111111002',
    'The Consumer Protection Act, 2019 (Act No. 35 of 2019)',
    'STATUTE_PDF',
    'Ministry of Law and Justice (Legislative Department), Government of India',
    'https://www.indiacode.nic.in/',
    NULL,
    '2019-08-09',
    '2020-07-20',
    'IN_FORCE',
    'VERIFIED',
    'Published in Gazette of India on 2019-08-09. Core provisions commenced 2020-07-20 via S.O. 2351(E); remaining provisions commenced 2020-07-24 via S.O. 2421(E).',
    NULL,
    NOW(),
    NOW()
),
(
    '22222222-2222-4222-8222-222222222003',
    'SRC-CP-RULES-2021-GSR912E',
    '11111111-1111-4111-8111-111111111003',
    'Consumer Protection (Jurisdiction of the District Commission, the State Commission and the National Commission) Rules, 2021 (G.S.R. 912(E))',
    'RULES_NOTIFICATION',
    'Ministry of Consumer Affairs, Food and Public Distribution, Government of India',
    'https://consumeraffairs.nic.in/',
    NULL,
    '2021-12-30',
    '2021-12-30',
    'IN_FORCE',
    'VERIFIED',
    'Notified via G.S.R. 912(E) dated 2021-12-30; revised pecuniary jurisdiction thresholds for District, State, and National Commissions.',
    NULL,
    NOW(),
    NOW()
),
(
    '22222222-2222-4222-8222-222222222004',
    'SRC-SC-NEENA-ANEJA-2021',
    '11111111-1111-4111-8111-111111111004',
    'Neena Aneja & Anr. v. Jai Prakash Associates Ltd., Civil Appeal Nos. 3766-3767 of 2020',
    'JUDGMENT_REPORT',
    'Supreme Court of India',
    'https://main.sci.gov.in/',
    NULL,
    '2021-03-16',
    '2021-03-16',
    'IN_FORCE',
    'VERIFIED',
    'Clarifies transitional applicability: consumer complaints instituted before 2020-07-20 under CPA 1986 continue before fora constituted under CPA 1986.',
    NULL,
    NOW(),
    NOW()
)
ON CONFLICT (id) DO NOTHING;

-- 3. Provisions
INSERT INTO provisions (
    id, instrument_id, provision_code, provision_label, heading, parent_provision_id, created_at, updated_at
) VALUES
(
    '33333333-3333-4333-8333-333333333001',
    '11111111-1111-4111-8111-111111111001',
    'SEC_11_1',
    'Section 11(1)',
    'Jurisdiction of the District Forum (Pecuniary)',
    NULL,
    NOW(),
    NOW()
),
(
    '33333333-3333-4333-8333-333333333002',
    '11111111-1111-4111-8111-111111111002',
    'SEC_34_1',
    'Section 34(1)',
    'Jurisdiction of District Commission (Pecuniary)',
    NULL,
    NOW(),
    NOW()
),
(
    '33333333-3333-4333-8333-333333333003',
    '11111111-1111-4111-8111-111111111002',
    'SEC_107',
    'Section 107',
    'Repeal and savings',
    NULL,
    NOW(),
    NOW()
),
(
    '33333333-3333-4333-8333-333333333004',
    '11111111-1111-4111-8111-111111111003',
    'RULE_3',
    'Rule 3',
    'Jurisdiction of District Commission',
    NULL,
    NOW(),
    NOW()
),
(
    '33333333-3333-4333-8333-333333333005',
    '11111111-1111-4111-8111-111111111003',
    'RULE_4',
    'Rule 4',
    'Jurisdiction of State Commission',
    NULL,
    NOW(),
    NOW()
),
(
    '33333333-3333-4333-8333-333333333006',
    '11111111-1111-4111-8111-111111111003',
    'RULE_5',
    'Rule 5',
    'Jurisdiction of National Commission',
    NULL,
    NOW(),
    NOW()
),
(
    '33333333-3333-4333-8333-333333333007',
    '11111111-1111-4111-8111-111111111004',
    'HOLDING_TRANSITION_1986_2019',
    'Transitional Holding (Pending Cases)',
    'Continuation of proceedings instituted before 20 July 2020 under CPA 1986',
    NULL,
    NOW(),
    NOW()
)
ON CONFLICT (id) DO NOTHING;

-- 4. Provision Versions (half-open intervals [valid_from, valid_to); unknown dates remain NULL)
INSERT INTO provision_versions (
    id, provision_id, instrument_id, source_document_id, version_number,
    content_text, valid_from, valid_to, legal_status, source_location,
    verification_status, amendment_note, created_at, updated_at
) VALUES
(
    '44444444-4444-4444-8444-444444444001',
    '33333333-3333-4333-8333-333333333001',
    '11111111-1111-4111-8111-111111111001',
    '22222222-2222-4222-8222-222222222001',
    1,
    'Subject to the other provisions of this Act, the District Forum shall have jurisdiction to entertain complaints where the value of the goods or services and the compensation, if any, claimed does not exceed rupees twenty lakhs.',
    NULL,
    '2020-07-20',
    'REPEALED',
    'CPA 1986, Section 11(1)',
    'VERIFIED',
    'Twenty lakh threshold introduced by Consumer Protection (Amendment) Act, 2002 (Act 62 of 2002); exact 2002 commencement date kept NULL until primary gazette notification is verified. Repealed w.e.f. 2020-07-20.',
    NOW(),
    NOW()
),
(
    '44444444-4444-4444-8444-444444444002',
    '33333333-3333-4333-8333-333333333002',
    '11111111-1111-4111-8111-111111111002',
    '22222222-2222-4222-8222-222222222002',
    1,
    'Subject to the other provisions of this Act, the District Commission shall have jurisdiction to entertain complaints where the value of the goods or services paid as consideration does not exceed one crore rupees: Provided that where the Central Government deems it necessary so to do, it may prescribe such other value, as it deems fit.',
    '2020-07-20',
    '2021-12-30',
    'HISTORICAL',
    'CPA 2019, Section 34(1)',
    'VERIFIED',
    'Original pecuniary limit of one crore rupees under Section 34(1) effective from 2020-07-20 until superseded by Rule 3 of the 2021 Jurisdiction Rules on 2021-12-30.',
    NOW(),
    NOW()
),
(
    '44444444-4444-4444-8444-444444444003',
    '33333333-3333-4333-8333-333333333003',
    '11111111-1111-4111-8111-111111111002',
    '22222222-2222-4222-8222-222222222002',
    1,
    'Section 107(1): The Consumer Protection Act, 1986 is hereby repealed. Section 107(2): Notwithstanding such repeal, anything done or any action taken or purported to have been done or taken under the Act hereby repealed shall, in so far as it is not inconsistent with the provisions of this Act, be deemed to have been done or taken under the corresponding provisions of this Act.',
    '2020-07-20',
    NULL,
    'IN_FORCE',
    'CPA 2019, Section 107',
    'VERIFIED',
    'Repeal and savings clause commenced on 2020-07-20.',
    NOW(),
    NOW()
),
(
    '44444444-4444-4444-8444-444444444004',
    '33333333-3333-4333-8333-333333333004',
    '11111111-1111-4111-8111-111111111003',
    '22222222-2222-4222-8222-222222222003',
    1,
    'The District Commission shall have jurisdiction to entertain complaints where the value of the goods or services paid as consideration does not exceed fifty lakh rupees.',
    '2021-12-30',
    NULL,
    'IN_FORCE',
    'G.S.R. 912(E), Rule 3',
    'VERIFIED',
    'Prescribed under the proviso to Section 34(1) of CPA 2019, effective 2021-12-30.',
    NOW(),
    NOW()
),
(
    '44444444-4444-4444-8444-444444444005',
    '33333333-3333-4333-8333-333333333005',
    '11111111-1111-4111-8111-111111111003',
    '22222222-2222-4222-8222-222222222003',
    1,
    'The State Commission shall have jurisdiction to entertain complaints where the value of the goods or services paid as consideration exceeds fifty lakh rupees but does not exceed two crore rupees.',
    '2021-12-30',
    NULL,
    'IN_FORCE',
    'G.S.R. 912(E), Rule 4',
    'VERIFIED',
    'Prescribed under Section 47(1)(a)(i) proviso of CPA 2019, effective 2021-12-30.',
    NOW(),
    NOW()
),
(
    '44444444-4444-4444-8444-444444444006',
    '33333333-3333-4333-8333-333333333006',
    '11111111-1111-4111-8111-111111111003',
    '22222222-2222-4222-8222-222222222003',
    1,
    'The National Commission shall have jurisdiction to entertain complaints where the value of the goods or services paid as consideration exceeds two crore rupees.',
    '2021-12-30',
    NULL,
    'IN_FORCE',
    'G.S.R. 912(E), Rule 5',
    'VERIFIED',
    'Prescribed under Section 58(1)(a)(i) proviso of CPA 2019, effective 2021-12-30.',
    NOW(),
    NOW()
),
(
    '44444444-4444-4444-8444-444444444007',
    '33333333-3333-4333-8333-333333333007',
    '11111111-1111-4111-8111-111111111004',
    '22222222-2222-4222-8222-222222222004',
    1,
    'Proceedings instituted prior to 20 July 2020 (the date on which the Consumer Protection Act, 2019 came into force) before consumer fora constituted under the Consumer Protection Act, 1986 shall continue to be heard by the fora constituted under the 1986 Act and are not transferred to commissions under the 2019 Act.',
    '2021-03-16',
    NULL,
    'IN_FORCE',
    'Neena Aneja v. Jai Prakash Associates Ltd., Civil Appeal Nos. 3766-3767 of 2020',
    'VERIFIED',
    'Supreme Court of India judgment interpreting transitional effect of Section 107 of CPA 2019.',
    NOW(),
    NOW()
)
ON CONFLICT (id) DO NOTHING;

-- 5. Provision Relations
INSERT INTO provision_relations (
    id, source_provision_id, target_provision_id, source_version_id, target_version_id,
    relation_type, notes, verification_status, created_at
) VALUES
(
    '55555555-5555-4555-8555-555555555001',
    '33333333-3333-4333-8333-333333333002',
    '33333333-3333-4333-8333-333333333001',
    '44444444-4444-4444-8444-444444444002',
    '44444444-4444-4444-8444-444444444001',
    'REPLACES',
    'CPA 2019 Section 34(1) replaced CPA 1986 Section 11(1) for complaints instituted on or after 2020-07-20.',
    'VERIFIED',
    NOW()
),
(
    '55555555-5555-4555-8555-555555555002',
    '33333333-3333-4333-8333-333333333004',
    '33333333-3333-4333-8333-333333333002',
    '44444444-4444-4444-8444-444444444004',
    '44444444-4444-4444-8444-444444444002',
    'DERIVED_FROM_RULES',
    'Rule 3 of the 2021 Jurisdiction Rules modifies the District Commission pecuniary limit prescribed under the proviso to CPA 2019 Section 34(1).',
    'VERIFIED',
    NOW()
),
(
    '55555555-5555-4555-8555-555555555003',
    '33333333-3333-4333-8333-333333333007',
    '33333333-3333-4333-8333-333333333003',
    '44444444-4444-4444-8444-444444444007',
    '44444444-4444-4444-8444-444444444003',
    'INTERPRETS',
    'Neena Aneja judgment interprets CPA 2019 Section 107 savings clause regarding pre-2020-07-20 pending complaints.',
    'VERIFIED',
    NOW()
)
ON CONFLICT (id) DO NOTHING;

-- 6. Date Rules (Explicit Date Semantics)
INSERT INTO date_rules (
    id, instrument_id, provision_version_id, source_document_id,
    rule_type, effective_date, publication_date, description, verification_status, created_at
) VALUES
(
    '66666666-6666-4666-8666-666666666001',
    '11111111-1111-4111-8111-111111111002',
    '44444444-4444-4444-8444-444444444002',
    '22222222-2222-4222-8222-222222222002',
    'COMMENCEMENT',
    '2020-07-20',
    '2019-08-09',
    'Consumer Protection Act, 2019 (including Sections 34 and 107) commenced on 2020-07-20 via S.O. 2351(E).',
    'VERIFIED',
    NOW()
),
(
    '66666666-6666-4666-8666-666666666002',
    '11111111-1111-4111-8111-111111111001',
    '44444444-4444-4444-8444-444444444001',
    '22222222-2222-4222-8222-222222222002',
    'REPEAL',
    '2020-07-20',
    '2019-08-09',
    'Consumer Protection Act, 1986 repealed w.e.f. 2020-07-20 by CPA 2019 Section 107.',
    'VERIFIED',
    NOW()
),
(
    '66666666-6666-4666-8666-666666666003',
    '11111111-1111-4111-8111-111111111003',
    '44444444-4444-4444-8444-444444444004',
    '22222222-2222-4222-8222-222222222003',
    'AMENDMENT_EFFECTIVE',
    '2021-12-30',
    '2021-12-30',
    'Consumer Protection (Jurisdiction) Rules, 2021 took effect on 2021-12-30 via G.S.R. 912(E).',
    'VERIFIED',
    NOW()
),
(
    '66666666-6666-4666-8666-666666666004',
    '11111111-1111-4111-8111-111111111004',
    '44444444-4444-4444-8444-444444444007',
    '22222222-2222-4222-8222-222222222004',
    'JUDGMENT_DATE',
    '2021-03-16',
    '2021-03-16',
    'Supreme Court pronounced Neena Aneja & Anr. v. Jai Prakash Associates Ltd. on 2021-03-16.',
    'VERIFIED',
    NOW()
)
ON CONFLICT (id) DO NOTHING;

-- 7. Immutable Corpus Release
INSERT INTO corpus_releases (
    id, release_tag, title, description, status, published_at, created_by, created_at
) VALUES
(
    '77777777-7777-4777-8777-777777777001',
    'cpa-corpus-v1.0.0',
    'Consumer Protection Initial Reviewed Corpus v1.0.0',
    'Initial reviewed release covering CPA 1986 Section 11(1), CPA 2019 Sections 34(1) & 107, 2021 Jurisdiction Rules 3-5, and Neena Aneja (2021).',
    'PUBLISHED',
    NOW(),
    'system',
    NOW()
)
ON CONFLICT (id) DO NOTHING;

-- 8. Release Provisions
INSERT INTO release_provisions (id, corpus_release_id, provision_version_id, included_at) VALUES
('88888888-8888-4888-8888-888888888001', '77777777-7777-4777-8777-777777777001', '44444444-4444-4444-8444-444444444001', NOW()),
('88888888-8888-4888-8888-888888888002', '77777777-7777-4777-8777-777777777001', '44444444-4444-4444-8444-444444444002', NOW()),
('88888888-8888-4888-8888-888888888003', '77777777-7777-4777-8777-777777777001', '44444444-4444-4444-8444-444444444003', NOW()),
('88888888-8888-4888-8888-888888888004', '77777777-7777-4777-8777-777777777001', '44444444-4444-4444-8444-444444444004', NOW()),
('88888888-8888-4888-8888-888888888005', '77777777-7777-4777-8777-777777777001', '44444444-4444-4444-8444-444444444005', NOW()),
('88888888-8888-4888-8888-888888888006', '77777777-7777-4777-8777-777777777001', '44444444-4444-4444-8444-444444444006', NOW()),
('88888888-8888-4888-8888-888888888007', '77777777-7777-4777-8777-777777777001', '44444444-4444-4444-8444-444444444007', NOW())
ON CONFLICT (id) DO NOTHING;

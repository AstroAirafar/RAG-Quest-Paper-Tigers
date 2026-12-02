# Dataset inventory

The local checkout of the [official MWI dataset](https://github.com/Application-Club-MNNIT/mwi_dataset/tree/3cfed5eebc228d1e5873160a139c9e3eee271046) contains 44 source files and 10,955,951 bytes. All 44 passed the audit. The 52,389 evidence records cover every database row, log event, communication object and textual document unit listed below. Git internals are excluded.

## Scope and measurement

The source README gives a July 1 through November 25, 2026 activity window, UTC timestamps and INR currency. The earliest operational log event is July 1 at 00:10:44Z and the latest is November 25 at 23:55:34Z. Document effective dates, project deadlines and viewer account creation describe other events. Each retains its source field and date precision.

Sizes and SHA-256 values below describe the bytes of this Windows working tree. Git checked out some tracked text as CRLF. A clean LF checkout can have the same commit and physical line numbers with different byte hashes. The audit computes the local fingerprint from sorted pairs of relative path and SHA-256. This checkout's fingerprint is `13d55be1edd787ac99db2c08d6621f76d5c14766558c0b4c88b9beebbf8d4d76`.

## Files and evidence counts

PDF units are physical pages. DOCX units are body sections or distinct header/footer parts. Markdown and plain-text units are sections with inclusive line ranges. Each communication JSON array contributes one unit per object. The cloud ACL JSON file contains one object per line. Each CSV contributes one unit per data row and its header occupies physical line 1.

| Dataset-relative path | Extension | Bytes | Evidence units | Working-tree SHA-256 |
| --- | --- | ---: | ---: | --- |
| `README.md` | md | 2,591 | 5 | `06483b3ed97f1512a6765a0d9f1c89e39c70b95856cd84d65a753b4f3059a2d1` |
| `database/mwi_enterprise.db` | db | 409,600 | 3,299 | `758ad230b711a726574754c3130b66513473bbc33cd43f1d437e4557e08cfe51` |
| `documents/Cloud_Configuration_Standard.pdf` | pdf | 179,404 | 3 | `7de44b2c6af0b6e4b177ed2b6ba62e8ec4f5cac4a449b505e4eac9d8146b800f` |
| `documents/Community_Guidelines_and_Transparency_Report.pdf` | pdf | 134,489 | 3 | `0475bea849304e7d902d83348e27e3e6666e8d9ca6b41c27d59a675cf198c781` |
| `documents/Copyright_and_DMCA_Compliance_SOP.pdf` | pdf | 163,867 | 4 | `f3f271b44b97615d1eda600f261d62a25fda7485c5f68a41c4e8e7bc92c33895` |
| `documents/Creator_Onboarding_Checklist.docx` | docx | 41,776 | 10 | `b4737d77bb45ccedc738c5f77c0f904d9ff0572a83743c9c782405f855b84e73` |
| `documents/Data_Breach_Response_Playbook.pdf` | pdf | 163,908 | 3 | `ff4592f56245facae0ef72685e9be6f5cb4759bb4861207aae295e27727772f8` |
| `documents/Data_Retention_and_Audit_Logging_Policy.pdf` | pdf | 176,919 | 3 | `38b894c6cfeb864b01b4e96fd1759f6c453f8ff3c9aa043a6fd5373e4c21ff5e` |
| `documents/Diwali_Festive_Promo_Campaign_Brief.pdf` | pdf | 183,783 | 3 | `7450a2cfda27aaa8c48bdfc233ea43d0ae558e8e51adf8458c4d4d640cb9c734` |
| `documents/Employee_Handbook_2026.pdf` | pdf | 125,296 | 3 | `144d25a24f75aa4067580792512765792d77f25cfa6992ac91e81d7470f5b310` |
| `documents/Incident_Postmortem_2026_008_CDN.pdf` | pdf | 156,966 | 3 | `f8b6e6b2abc2f9ce1df87846ed63969ea811cf943fb9790cc5bc2ff503135c0a` |
| `documents/Incident_Postmortem_2026_012_Chat.pdf` | pdf | 157,447 | 3 | `c75b18c5dd2e902dda0e66c6d2b689122e147ab2df9d00d5a80660f9c2329371` |
| `documents/Information_Security_Onboarding_Guide.pdf` | pdf | 213,079 | 3 | `07f206efacad5f45f1cb11e93ce4ca5fbd6347ea9edba24fd85049692a533c95` |
| `documents/MWI_Creator_Monetization_Policy_v4.pdf` | pdf | 171,440 | 4 | `f76480c3631a89efba905f6f68dce9ee6e9ab5d05f2788c713becfaf72e10f07` |
| `documents/MWI_RTMP_Ingest_Architecture_v2.pdf` | pdf | 176,303 | 3 | `e7c40f35f756b871ba0b9294cc5f4fabd895beac47f13e1475ee70a30c565f4f` |
| `documents/Moderation_Team_Shift_Schedule_Nov2026.pdf` | pdf | 265,865 | 4 | `51940d6160df7cfb1797b63e1e58d19e412b35e95ef543f1e70c23c5f79d79fb` |
| `documents/PR_Crisis_Communication_Template.docx` | docx | 41,180 | 9 | `646481dfc295184df0c37387cf94350cac483f22e535f056297d6dbde0bbcd66` |
| `documents/Partner_Contract_Guidelines.docx` | docx | 42,156 | 12 | `8ab68b4c6ced85572c6d718b5a9fdcb1fce5e132e6dea9f664a5e0923ad3cc44` |
| `documents/Payment_Gateway_Integration_Spec.pdf` | pdf | 205,369 | 3 | `2c9f924cf1cae6cc0e063e39c406146dbe448cd5625bf0858e49fb412560e3be` |
| `documents/Q1_2026_Town_Hall_Minutes.pdf` | pdf | 162,610 | 3 | `c3a638b1c96526c7cada27a9aefc9feb76036c5eb184ba6d50da7f1027f92817` |
| `documents/Q2_2026_Town_Hall_Minutes.pdf` | pdf | 152,296 | 3 | `86adea84fd797a2f93ac0835f9426d165a5602a186fdeb39f605f6077afa9dac` |
| `documents/Q3_2026_Financial_Summary.pdf` | pdf | 185,365 | 3 | `6b64e991763709ab5af4f2b98710b9565aad66205302e59ec99643ff43b2fb96` |
| `documents/Talent_Agency_Partnership_Agreement_Template.docx` | docx | 41,578 | 10 | `d2291f24abae09bb121ac4ba6a450bbc9662e4d84008a0780a668c07732541fa` |
| `documents/Trust_and_Safety_Anti_Fraud_Policy.pdf` | pdf | 157,168 | 3 | `6c582f690056b24b3d5000e15651bbffd1a6bcf8020e995c724f3bf577f7a93b` |
| `documents/Vendor_SLA_Cloud_Hosting.docx` | docx | 41,148 | 8 | `f9e81598fcb9ac0f1de830095db331eb3364fa4e8b60141670c96254427cfcdd` |
| `documents/Virtual_Currency_Economy_Design.pdf` | pdf | 199,332 | 3 | `7cde97997ba3af974186553794b4744f684c3cab1bc8b727eb0cfad4f07069e2` |
| `documents/WebRTC_Low_Latency_SDK_Overview.pdf` | pdf | 139,410 | 3 | `725d53147d74e4bbd3d07c407343dc5b019a80748e5418348b43cd29453ab906` |
| `documents/changelog_transcoder_v4.txt` | txt | 7,665 | 12 | `f5cb48efbbd273b3bb1083a1b6f4ed8339c9805aa4b4d328fee9a03e170f274b` |
| `documents/internal_glossary_and_acronyms.md` | md | 8,018 | 6 | `bd7f1afab8c7c15f9f7f27eea98157ded00ea782d39571de4e91616761613ade` |
| `documents/release_checklist_q4_2026.md` | md | 6,254 | 10 | `59797c0aa784b00c6ddd802353acd44869f085db04dbbd89e54193643d2f5553` |
| `documents/sre_oncall_runbook.md` | md | 6,477 | 12 | `6004b54aa6d915481032d48404567481c0ce348cd6c9586caee1cda9b7583f3d` |
| `documents/support_escalation_contacts.txt` | txt | 10,882 | 8 | `94e4d2d60655a3a9074814ac92261719dcaac7030f473fdf101f2520d90c6fa9` |
| `emails/attachments/dmca_notice_apex_audio_vortex.txt` | txt | 1,741 | 4 | `362deaa81974153c47b662f2666fdc11baa02a26157f5b4520637baf41c02d2a` |
| `emails/attachments/hdfc_fraud_alert_nov17.txt` | txt | 2,345 | 4 | `959676a149cbdd4234a461872e90c50e8352204ed5f6ad28636b91aad5595a9b` |
| `emails/emails.json` | json | 238,564 | 200 | `a1f31beb1ea2b7bbb64783c4baf31da59091e0c1a88a92f1292928a195db6631` |
| `logs/auth_access.log` | log | 521,192 | 5,000 | `0cdfb09bf165a2de01e0ec13b2d1a0aa45d9a785a000d3b1ce7087940fc27292` |
| `logs/cloud_acl_audit.json` | json | 2,136,637 | 8,000 | `22f7ce8bb78b0a653fe5ab10e4470984f46252c5b1ba0747739b7b4df5fc1c9f` |
| `logs/gifting_events.csv` | csv | 911,736 | 10,000 | `603963585d7e16ac44fc333b60072075cca472b22bfde3789f0d7458f7b559c7` |
| `logs/moderation_audit.log` | log | 693,380 | 5,000 | `ecd93191c28ecfc47303b82fa546251cec20c1d58b1648aff2f658c253d4cd5d` |
| `logs/payment_gateway.csv` | csv | 765,862 | 10,000 | `45c010634ace476ecbc76c57aad90569dadcfcf67ac3b9ea0f4b074783bd3081` |
| `logs/rtmp_ingest.log` | log | 1,285,931 | 10,000 | `bea2367be0c22786323030a898c23874fcf1a43d962e7a0fae433e209e221719` |
| `slack/channels.json` | json | 6,938 | 7 | `a7d1d205d8c66b0354bbcc50e3cbe3ea799b5ca3e94eaf087928ec822e9a462e` |
| `slack/messages.json` | json | 246,323 | 650 | `9fd4a2b31809c47d3997890129b34c69eb6391be0320a4288ba24bcdd5544cc9` |
| `slack/users.json` | json | 15,661 | 60 | `8ef838c7790f962f0967b75be8686089a3ed801db609768875f4c5582a0b3364` |

## Interpreting related evidence

- **People and access.** SQLite employees and Slack users share explicit employee IDs. Channel membership, role permissions, workstation IPs and authentication events provide separate records of directory membership, entitlements and activity. The source of each observation remains available.
- **Creators and money.** Creators link to agencies, channel status, transactions, payouts and moderation records. Gateway events can share a transaction reference. Gifting CSV rows have no transaction ID. An aggregate over joined event rows can count money more than once.
- **Communications and documents.** Email thread IDs connect correspondence and attachment filenames identify local files. A Slack parent uses the channel and thread timestamp. Policy document IDs, versions and effective dates can be compared with messages, ledgers or operational events that explicitly mention them.
- **Streaming, moderation and incidents.** Ingest and moderation logs contain both tagged events and narrative process messages. Incident IDs, actors, creator IDs and resource names can appear in the incident registry, postmortems, messages and logs. A shared identifier supports discovery and requires interpretation in context.

Run `audit` to regenerate the per-file counts, timestamp ranges, checksums, source profiles and machine-readable SQLite data dictionary in `data/processed`. The [architecture](architecture.md) documents the shared evidence schema, source locators and provenance contract.


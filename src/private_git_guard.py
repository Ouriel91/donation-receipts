"""Fail-closed Git index/history audit; no import-time actions.

.gitignore cannot protect tracked or force-added data. Local hooks prevent
accidents unless bypassed; CI detects after push. Hook installation is explicit.
No Agent Loop approval, Docker isolation, Git config, refs or history changes.
Detection is heuristic: unknown schemas, encodings, encryption and formatted IDs
can evade it. Exact reviewed byte pins never bypass secret scanning. Host tests
must verify real index/history/hooks; inspection cannot replace secret rotation."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import PurePosixPath
import re
import stat
import subprocess
import sys
import tomllib
MAX_BLOB = 512 * 1024
PRIVATE_PARTS = frozenset({'exports', 'submissions', 'data', 'private', 'cache', 'caches', 'runtime', 'receipts', 'reports', 'accounts', 'secrets', 'tokens', 'logs', 'section46_evidence', 'evidence', 'snapshots', 'backups', 'backup', '_archive', '_qa', '.aws', '.agents', '.codex'})
PRIVATE_SUFFIXES = frozenset({'.whl', '.onnx', '.pyd', '.csv', '.tsv', '.xlsx', '.xls', '.xlsm', '.xlsb', '.pem', '.key', '.p12', '.pfx', '.sqlite', '.sqlite3', '.db', '.log', '.zip', '.bundle', '.bak'})
TEXT_SUFFIXES = frozenset({'.py', '.md', '.txt', '.json', '.toml', '.yaml', '.yml', '.ini', '.cfg', '.ps1', '.sh', '.xml', '.example', '.wsb'})
SAFE_NAMES = frozenset({'.gitignore', '.gitattributes', 'pre-commit', 'pre-push', 'LICENSE', 'Dockerfile', '.dockerignore', '.fictional-agent-workspace'})
SYNTHETIC_BINARIES = {
    'harness/attachments/fake_receipt.pdf': '1bec9fc5ea4469bd894d2f45ec34a44693c321fa1c34eb8187397ae13850456a',
    'docs/assets/synthetic-combined-excel.png': 'a78796db2289f11c15e3cae6b393ae1330a0b8e844c54200b3484f9dff4f36ba',
}
SECRET = re.compile('github_pat_[A-Za-z0-9_]{20,}|GOCSPX-[A-Za-z0-9_-]{10,}|ya29\\.[A-Za-z0-9_-]{12,}|1//[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{30,}|-----BEGIN [^-\\r\\n]*PRIVATE KEY(?: BLOCK)?-----|\\bgh[pousr]_[A-Za-z0-9]{20,}\\b|\\bsk-[A-Za-z0-9_-]{20,}\\b|\\bAKIA[A-Z0-9]{16}\\b')
REVIEWED_SYNTHETIC_SOURCES = {'tests/test_registry_recovery.py': {'92771ae4fd492906ea1bd8ca4d8334524fbdd4a2f04c13140bb0489acc2132cb', '46609ee49237d84f629221868866a5552213c10d7915005d26ed8c7cefdaf6ed'}, 'src/registry_csv.py': {'3459ab31a06c553d9ce1a3b1c9216791ec8aa67c162340a8d1ef08de7400ea8c', '0d3719faf8f757573d2258015b10bb4f20999cfa08783fb661bc34c1a150407c', '981724168f4b1fa3dbf1d7bd9e2c3b97dc90ce4586b42a152e5e5a29d088da2b'}, 'agent_loop/tasks/official_registry_acceptance.py': {'6a2d17958f6ca39223ca6ed245a1c4e2ec350ffdcfb2e21ac442e9f3ba403ef9'}, 'agent_loop/tasks/organization_cache_v2_acceptance.py': {'0a06b39eed247a874a59e728de0dd4cd78e4700b3d1eb5fecec07eba15a3bc1c', '169da8ccf56ff7e69598d8a5507079062e559c07585940d6579db38545646c29', '6bd0c6e3371b7797ce5027e7312d83e3c21332cb3d6d1fe60c84460feb068d67'}, 'agent_loop/tasks/private_guard_acceptance.py': {'d26eed2a4be279d9b08bec33a5ebc4c2eadc0e68f431d83e31a79028f53afa8a'}, 'agent_loop/tasks/registry_csv_acceptance.py': {'57a1716569a4bcfe54401fb152fa5d9761022512e27c9d25a02f54ec01095f83'}, 'agent_loop/tasks/section46_acceptance.py': {'5cccdb07f399e27ae0b76e59c3ec34aea5938ae0e55cfc9905774d0df2b733ae', '99abb64f4042437b71783aff9c48ba6971c864dd2ea73b7bd8b34a41fe05eb22', 'db2ba72a620872e9adce71020e525e003c3a24ccaa31d10c099f26b6a64110da'}, 'agent_loop/tasks/weekly_registry_acceptance.py': {'56d4022a910ff55d8dedbf90aeeb07d35ee9ff5d5168c1bf1b6e9a1b477115e1', 'ae7b08ef60dc2a21cf751f17c843edef0a1bb57db0561ef325ff42f3c46b0f0b', 'ce5b2d7aae4fff9feed1f6f20e6c554b63c8c4fbbb179593b181c039231c9874', 'd95a1c2d0cf5f626180e2be2e7bddf57247e11aa86f04c49398619b7384fb5aa'}, 'debug_registration.py': {'40a445137b8cd181d2248e45b04f9e33351cda581c2170486af17e2fc71cdb24'}, 'docs/AGENT_LOOP_ISOLATION.md': {'65f6553aa199f606382f83f5b586427f8958125f7752460ef3a203ee1fc2c8a1', 'b64c397245bfe00ea05b5b1856e9e03353b478a911389bbd45191e54c4e5b1ff'}, 'scripts/compare_pdf_engines.py': {'466f0205a7569bb989ed178fbfea4cb2399b8c26f90022889e1b1dd27d2c482d'}, 'scripts/debug_registration_extraction.py': {'0b6fdd12af3339d44e89cc88807dc5195afcb703015e4be8b68e1adaca10421f'}, 'scripts/smoke_organization_enrichment.py': {'21daec69a990912d1c5b79f82ca7483b84554cbf7b34da89ef5c17f199c06495', '9c983e05a6cbf178c426535f04bef5673b16c5a2566ca58d4adecdeaac313777'}, 'src/organization_cache.py': {'ff78f47e78237a609267bc04b63f5c719dc41eaab25eee0864e062761b7cff51', 'ade1f43f3882cff9ca5f9740a131b71d1b21e1633b1e0274d2cfa79040643f1c', '29a184709f7997de2755c5e3d84ed292ec4c0373d6a1b13a98b0d92a994ecd56', '58a08f2facdaebdcc606fce633bc0e28d22694bd99a80b8cfe834218016a12ce'}, 'src/organization_enrichment.py': {'2a62921863af1e3c72e1cd801248b608a1ca5ffc3d095df915ef68a139c42f34', '4bef9311a9168d455b8d458aa33b14cb28d45181b86de9af421942cec3e636a2', 'd39324d48f1f4de4b7aec8b810e6d27ec1f6f584e75fe2ce4791da4d0c1c3187'}, 'src/private_git_guard.py': {'6d1d9cc8e68028e9a52d5b48218eee63779a9279fbe7faec919b39c093696ea5'}, 'src/providers/gmail_auth.py': {'d61879b9cb6190d8b16728387324dc9ae5fd5187819a1209ba54ec9eaf431526'}, 'src/receipt_deduplication.py': {'4f2b9a6cfc04081d1cf61a0e05973b3626e768893fd0ad687f258fd843929ccb'}, 'src/receipt_metadata_extractor.py': {'05136cbbcdc1fefcfc4613ef84d9584d781ecab0f28669e15126738af998f116'}, 'src/receipt_summary.py': {'35abad776000eaf687b6d10a62b410cabb269e87fced8aaf85c2c1717f90cc31'}, 'src/registry_sync.py': {'c1427641c7597b539b521bc57231601f475b9d9e16e865e79b71c7b6bd8795ed'}, 'src/section46.py': {'58ff22b34cf1130794d819bbb036009f9331b76b192e1af9948059a59b12c766', '7c6394cd884f0b605892eebc8568bdcab19b82f853550fa8495de14bfc0cba0a'}, 'src/section46_cli.py': {'493a1127032505a0aed3572e84c16b63c0441a1f06871911b5eac52eb967406d'}, 'tests/test_account_config.py': {'b99a322b6a7e5bf85d7b06fe21bb4798d9b1de67cdfbe4e1bea9d9e4f05e4fa4'}, 'tests/test_extraction_quality.py': {'32e3ea7576be1e1629ed59554a6ba8b736d4723fe29a473fb50b06c5988e2a9e'}, 'tests/test_gmail_auth.py': {'3c640b40bbb2866706d77dfecbb90ccce62922e15d9b05d281dcf445fdc0e6e0'}, 'tests/test_gmail_provider.py': {'633523f43673735a78c258ed56b71a33b740f6d9ac71eeb22aee736943442dbc'}, 'tests/test_organization_cache.py': {'2cf2ff7b4366b336f6f11967d00f6b1eae8692440ad785197242330ced87810f', '7116a341d39f35ca47966977f72cc325b9fb46d382aa7a64a395fa8caedaa14e'}, 'tests/test_organization_enrichment.py': {'073846505eec3721b1105be5450f9452d22ab2d0d47deb81b52a2e827f10382e', '495be3bf53a06669d531219bdf47a1ec98beee7dcc484b76bd050133ff265883'}, 'tests/test_private_git_guard.py': {'0a99753e1982c77876f7fd272596419f24701f622863b3f15e8979e67a2ed8a6', '0e8d30386ed0d35f05b48f219ce932fa579d888b88287019e9b1ea35026c78b3', '838ed867f2a4d2dc197e2ba5ee8e50fb24a7c91d79b88d9cfe26dff7e88678c6', '988b35e1189321d6af6fcca1551734d45f2de3ed62cef0f5592e5bccab33b451', 'fec68b66b53f584a5c9107371f2f89aa106ff61662ff666031cf76a8328b7c98', '165d9eb6a801a82c5a3017973e938a1fa7bc83a899441e038d114a76ae392cbe'}, 'tests/test_pymupdf_fallback.py': {'6d405f9d092461d9f9f51e0c45a24af4d3f1eb55827eb84488e3e2a105637e49'}, 'tests/test_receipt_deduplication.py': {'a71ca6116065cfe7d0dc2ce6e19cd92087405d03a24a16164a3241515d6e0d1b'}, 'tests/test_receipt_metadata_extractor.py': {'872d2fccd5ea29938895ccdeb9df62b1d8165a22e45799d44b452ec323b35642'}, 'tests/test_receipt_summary.py': {'1d0e036e7d97f3f268846fe5283efcefa28e0f52b8a3f5e8b174da87945216b3'}, 'tests/test_registry_csv.py': {'02a21ee2aec5bd7494dd97c9940c4efb311e20ee94e7cca318eff4eb7a94903f', '7427cfb0d05e83731cff594636f2a8fdb38f843feef6e81807ff452153a888be', 'bd8e7bd7681994712a0d9bbba128ea93213f8fc7dd1c7a147633c06fb900a34d'}, 'tests/test_section46.py': {'0f9cd529948a8d290d6bbda82b26b1e49f3b6dd7ffe1256cdb1274a9c47d35b0', '1e83aef33b866b7c6ebf0f5548f310e95892e637590cba60385a4d66fc91f021', '269def154c5b1332f7bd5ba138aaec322e90ba25ec9903b62a1a10957dea33b5', '895fc45f27bb28239255113624bddf54bc375b025f229360fc9c65aebd094c19', '9e741cf3c16890cefef9d7377be854b2fd2decda48c5667d711bcb66f0535838', 'b9ecbc850ca701144cb3f519a143d3b47b62996ba88602d07d86fea9d69b7066'}, 'tests/test_weekly_registry_sync.py': {'06f443dbd55f792133b9dec8245db2b3aeda3e0afcc2b87234f8b03782fffddd', '27d8067ca93b4720406a22cc67a31b9da00370a49894c4577f63e2631eee3191', '45e7ac00eba514eceaa02cb21796032ec285fe765158a0481257669454b689bb', '99341eb6f3e0e07888800383e865d15593263a36219e33b8fada3f4f706fa2c3', 'd13a4c4f781402aedc42ded6a5afa6ec6ad210b13142e87f9e121ac9fc845f3b', 'f0c85ab9c3050ecaac6e8937eb61d80fc9d81fa9cb26b295e5ee455b5d4f8b2f'}}
# Phase 4 source/synthetic fixtures: exact reviewed bytes; secret checks still run.
REVIEWED_SYNTHETIC_SOURCES.update({
    'src/enrich_2026.py': REVIEWED_SYNTHETIC_SOURCES.get('src/enrich_2026.py', set()) | {'b35a011895c15596ac1c6703687c1c0d5ff299dc1ca8a3600ff45681452a2c27'},
    'src/organization_enrichment.py': REVIEWED_SYNTHETIC_SOURCES.get('src/organization_enrichment.py', set()) | {'d7c8e53e414d03bb2cea24779ddd29e942c10f4e76b763f0b7a05a2bbc663fec', '6830b165d084ea664f5f7093deceb1624729aa49152a60857b4aa90478c8a2cb'},
    'src/section46_live.py': REVIEWED_SYNTHETIC_SOURCES.get('src/section46_live.py', set()) | {'bc2075250640e26512a8454795c959702d13b925f6147143aa0a54a3fbfb6e52'},
    # Exact QA3 private I/O and published implementation. Secret checks still run.
    'src/private_runtime.py': REVIEWED_SYNTHETIC_SOURCES.get('src/private_runtime.py', set()) | {'2ee81f8e4be626abd13dadf35a8465dc39fc92252d367fcd9bf8f0344a909330', '68a0b942ce004a8d70774d604d374b2823f89fc5d5f5646e7d9e76bdfa137d04'},
    'src/registry_sync.py': REVIEWED_SYNTHETIC_SOURCES.get('src/registry_sync.py', set()) | {'63b9e28fa4433eea10dbb7b1364003ad91f1f22246fcf3d759f59bffdca50dbe'},
    'src/section46_cli.py': REVIEWED_SYNTHETIC_SOURCES.get('src/section46_cli.py', set()) | {'6ff448360ccb7c96951a9482fa31eca554a1e8fe61e8fb97cd5d0a082a9c1f34'},
    'src/section46_recheck.py': REVIEWED_SYNTHETIC_SOURCES.get('src/section46_recheck.py', set()) | {'4a275b65dbed742b67adef2ca8dacf049a5aea794d9b4bf5fa56bece4eab475a'},
    'tests/test_registry_root.py': REVIEWED_SYNTHETIC_SOURCES.get('tests/test_registry_root.py', set()) | {'1d47439598f0e5256772ff0285d7d170c8168b215ff521ae91e454485b886566'},
    'tests/test_section46_recheck.py': REVIEWED_SYNTHETIC_SOURCES.get('tests/test_section46_recheck.py', set()) | {'0c14835088da43e9d1cfbad947d1d895d9d7e683986ccf0303082246f283c310'},
    'tests/test_registry_recovery.py': REVIEWED_SYNTHETIC_SOURCES.get('tests/test_registry_recovery.py', set()) | {'0220f735c6a524376194fcdf6a195974ef68dc5ecc48c3ea52fe62c92e157b61'},
    'tests/test_section46_live.py': REVIEWED_SYNTHETIC_SOURCES.get('tests/test_section46_live.py', set()) | {'ff6bcca184de9873a729b1a5d005cc0d05b8914d9665bf8d36cd73001a4d4d8c'},
})


# Publication review: exact schema source and generated synthetic fixtures.
REVIEWED_SYNTHETIC_SOURCES.update({
    'src/annual_baseline.py': {'5827d504b88515fc49751f2092cd361f935ae0df9bc50c125dcc336afd63145d'},
    'src/combined_report.py': {'5f0ddf51e8e6e140e7286324f47234051cd7a50bd054696ce81e5e13194ac710'},
    'src/delta_sync.py': {'fbe2a3447c8c550c8ccd998b02d4f6291fb999a5bd7510d6bc406de50fae57d2'},
    'src/logger.py': {'5bda4b00f4d44a1444e43a831e345a4e5849f3e6628588d6d3e6e11800601240'},
    'src/manual_receipts.py': {'98cf1a6ba855dce3e8b6fc8c0c1ea92b07b4375d159f279e129d69e14ab3d72b'},
    'src/providers/gmail_auth.py': REVIEWED_SYNTHETIC_SOURCES.get('src/providers/gmail_auth.py', set()) | {'7fa0438bd3a1a58d023c40e9212a1b11259ad1cc7bb8c0131eb846757f5719fc'},
    'src/receipt_deduplication.py': REVIEWED_SYNTHETIC_SOURCES.get('src/receipt_deduplication.py', set()) | {'d6dc4f9b56618bd25a840d0ec2b5c79cfde07f9a648c4f44da8c68602b98ecf6'},
    'src/receipt_metadata_extractor.py': REVIEWED_SYNTHETIC_SOURCES.get('src/receipt_metadata_extractor.py', set()) | {'338ac10a5ac8e4a52da72bd069d3a79851bcfd04cd3d0afde8bec912be699ab8'},
    'src/receipt_summary.py': REVIEWED_SYNTHETIC_SOURCES.get('src/receipt_summary.py', set()) | {'c44228952ad81829c46cc68581cd72ddc8b4594ade71ae7286b394cec2704c8d'},
    'src/report_layout.py': {'9782941d5f4b063ddb7410a43c37f80e26cc2e4f378bcc9904fc81c040e033d9'},
    'src/rescan.py': {'2dfa8b11e7d6b3a0c2e26211e2573c76cb9138e26350b1609b23f90c4e631c26'},
    'src/section46_live.py': REVIEWED_SYNTHETIC_SOURCES.get('src/section46_live.py', set()) | {'57f05c818e29321d56c2602824bd3513ce24d9a88036f0c05b7e9e4100b52a8d'},
    'src/sync.py': {'98542f443a72dcc9923d56dd5d655e591e0e2e599915d555605960c90d21dec8'},
    'src/sync_review.py': {'60c5c1e80ff2e159cb7662b02df9bc275b317ec510db2d9a5b14d7708ec2f305'},
    'src/sync_state.py': {'875378dc7e5587a3ff8fd3092b418068eb1f7268e51ee8164fcbcf9a5f6a9dad'},
    'src/sync_workbook.py': {'b1e01a08703d1051e7483ca0f84a31c5c12fb00882e128473633a7c33649db19'},
    'tests/test_annual2026_integrated.py': {'946366b57c653c1903a69196f270517562c937748e6eea7a1d442a37e5556aa4'},
    'tests/test_annual_review_entrypoint.py': {'e963a9975663ffe9c0f5e01e521aecb77b16dcd8be2120caf4363fdd23f43385'},
    'tests/test_combined_layout.py': {'85e4e4a2105cab1546fb7730be972f284dbc21d6ad84dbfcf800943fcfc859c6'},
    'tests/test_current_annual_product.py': {'33e2c9a5a15ccb6f3dd700ba099d36bc91149087a9ad589ba7c9d25d62cb9ecb'},
    'tests/test_delta_sync.py': {'92ef381054f6c812fecf059c82544f2dc7835b2ddbf93c3dfb6aa23244ce3464'},
    'tests/test_final_acceptance.py': {'fb8237ce5256b43248c1cd4dcfb1af6069c69db32773a28846fd5cb8fb61e0bc'},
    'tests/test_final_manual_observed_layouts.py': {'d2d9bd9f0f1fff175eff2ba90dbfdf09be285025c8bd44570424bc6d0ce13acc'},
    'tests/test_final_manual_publication.py': {'84445b59f3380646ed66578a3279196ec6ba18e45183b602a108f77889e578c0'},
    'tests/test_final_oc_policy.py': {'64851d57729d603f5011611c5ac2049d6a3a954633466c2d6d5e3d6c5310d531'},
    'tests/test_final_product_policy.py': {'13cf7d00af6a61f5c18e8ae786ddac0c0676efeee1e3634bf3cb992d0579d1d8'},
    'tests/test_gmail_provider.py': REVIEWED_SYNTHETIC_SOURCES.get('tests/test_gmail_provider.py', set()) | {'b2d7f35a1ac7406d27b6ec40cee78d7c705f95505bd7524df5f294d6e1666aed'},
    'tests/test_historical_corrections.py': {'97f0ef2aa685dff58eca0876350c340f319ddab26df9cb0ec898515c4342b038'},
    'tests/test_historical_review_closure.py': {'7c360cafe2f9793d52d0e870c346b7ca59f26c7b76c39ed7f836fe34c43c40ce'},
    'tests/test_july_oc_review.py': {'a2a254913560b1cc708f881678047dbe6fa3abc5ff25b5830caad890bd78a64b'},
    'tests/test_last_manual_extraction.py': {'28fa99d10c6261fc3e13ea0c3f4553999d83052357c0eb7f811ff516b18ca6df'},
    'tests/test_manual_combined.py': {'eed0ee841e1eefb8ff5e250376c6d524e97bcbedc670c109951ea18941426261'},
    'tests/test_manual_lifecycle.py': {'e7d603d88e4907a479cf57c4cc6f51e8f3571041b109d29999a76607f519185b'},
    'tests/test_manual_review_quality.py': {'44d7ca645862cbce50e94c9105b13378b370a11b095e3f65a3947707aa0216d7'},
    'tests/test_observed_receipt_layouts.py': {'985f74d31a85b221ffefbb3108d4c05f961e0871c353cce45465d2f4baae53e7'},
    'tests/test_pdf_label_evidence_tool.py': {'5aa4c90d2c30e2e14ffb0dbc3fd4012dd7654bb10680ec72182f268dc7c21cae'},
    'tests/test_phase2_identifiers.py': {'110002c883f070fdd98dbb8c867a4dc8a13ce814985775f92ed8654719221633'},
    'tests/test_qa36_semantic_identifiers.py': {'215ca6ff2d5e3fac8953c2db9550f135b5e56a4d43af6b925e1699674b807e00'},
    'tests/test_qa_fixes_2026.py': {'bd49750353fad2ceee061bd615e3a6d0f6459a596839a6dfed25c3306dbf3f58'},
    'tests/test_release_audit_followup.py': {'4ad45b4601d137c641a5252b78934ca190d56b52802b1027348d278e1c7daa07'},
    'tests/test_release_identity_candidate.py': {'d3dd6976c14f89f3bcdcb0acdbd9c6abe6575e512617b2f2455a0b99ae6c5e1c'},
    'tests/test_report2026_core.py': {'0d0a57aca89f15bc2881e24dec5b848a7c0cc6750d70168600150ce15c0c60cd'},
    'tests/test_rivhit_compact_total.py': {'dba480857dccae6951f6a82639199d36eea826bc02d3a39dd53259248d0b9ae3'},
    'tests/test_shared_receipt_extensions.py': {'f8d98ca0f7e67fb273efe07521a77c085f964be8a643046fd74236a84ee10af5'},
    'tests/test_sync.py': {'aaebb43842f61685df828ebc46ed7a113fbde3821f5ff94972a826d760049297'},
    'tests/test_table_amount_release.py': {'84779b2c0e7f9a39cd3217431133cf7d58911e8e9fd1bef1f1713ef9712bd08f'},
    'tests/test_task_c_rtl_header.py': {'28a9b41ed72038567b7f3e55afad7445590fc078cd5f30625e8e09c44580a9d5'},
    'tests/test_tax_layout_extension.py': {'c29588c4e9541a068d18c5bfac40937a39f83d2f9effa77b734863e587bd2a1f'},
    'tests/test_user_scope.py': {'51168c5f1cb14116ae4efba125b6e2aadf76d9102f7b086f65c8d8616e141370'},
})

# Phase 3D operational schema and synthetic coordination tests. Exact bytes only.
REVIEWED_SYNTHETIC_SOURCES.update({
    'src/combined_report.py': REVIEWED_SYNTHETIC_SOURCES.get('src/combined_report.py', set()) | {'7069add2bc6afd333cb12e8a08dc0e3d89cc82c41b7230e066db45f6927fac3f'},
    'src/delta_sync.py': REVIEWED_SYNTHETIC_SOURCES.get('src/delta_sync.py', set()) | {'6f62240fa46cd4d0e0cdcd653e898253ab57539c8a150c381091b516ed244a80'},
    'src/manual_receipts.py': REVIEWED_SYNTHETIC_SOURCES.get('src/manual_receipts.py', set()) | {'c2e0c23d1408d7bfb3bf884659292221609fb242b3ab00d0d7c3068aa8a0ef52'},
    'src/private_runtime.py': REVIEWED_SYNTHETIC_SOURCES.get('src/private_runtime.py', set()) | {'13feb17a52dab2f21c4d7dea3161636303af771262211393199960c4682a58cf'},
    'src/sync.py': REVIEWED_SYNTHETIC_SOURCES.get('src/sync.py', set()) | {'b00df6adc573d67520f3467dea66570155feee9ed1099b176a8f8a68e1ef5aa5'},
    'src/sync_state.py': REVIEWED_SYNTHETIC_SOURCES.get('src/sync_state.py', set()) | {'06b710dd64a0d556650abca1b0c49c3376983ba6fdfaf7744ca529067deff828'},
    'tests/test_product_coordination.py': REVIEWED_SYNTHETIC_SOURCES.get('tests/test_product_coordination.py', set()) | {'5cfebc8c2c15c2583020ec881a4c33edc9a921542840dd6ebb9e827ecbcb4dcd'},
})


# Phase 3 publication: exact workbook schema source and synthetic fixtures.
REVIEWED_SYNTHETIC_SOURCES.update({
    'src/sync_workbook.py': REVIEWED_SYNTHETIC_SOURCES.get('src/sync_workbook.py', set()) | {'780a3a0500c9bcf4220fc1ac087ef24d99db13e0682ca9dd6a92eb302bd5f5aa'},
    'tests/test_phase3c_publication.py': REVIEWED_SYNTHETIC_SOURCES.get('tests/test_phase3c_publication.py', set()) | {'4b263df2045cfd1b9581bbf5aff377fcc52293c5cf3dfc5152d26516f0012e6f'},
    'tests/test_product_coordination.py': REVIEWED_SYNTHETIC_SOURCES.get('tests/test_product_coordination.py', set()) | {'28355a367db128cf2ceda4b24c3c2109ac71cfa0209af4bf8f2dec8210239007'},
})

# Historical receipt review changes and synthetic fixtures checked for publication.
REVIEWED_SYNTHETIC_SOURCES.update({
    'src/manual_receipts.py': REVIEWED_SYNTHETIC_SOURCES['src/manual_receipts.py'] | {'ed1d7a1a8b5766a39ea633688fe2d4ac9cfcff0fbd4e9e68778b92137bbd3d30'},
    'src/receipt_metadata_extractor.py': REVIEWED_SYNTHETIC_SOURCES['src/receipt_metadata_extractor.py'] | {'8b5b6123fb88a2b6767d259d7dd90249dd3b3a584ab07ebc4c48537b963baecd'},
    'tests/test_manual_duplicate_resolution.py': {'17b80fabc1946289586d51baba3460e196384b34015f872adcc06256e7f697fd'},
    'tests/test_number_first_donation_title.py': {'161a0cf9e6c3e33149470fbaa248d1b4bd410e5e6e8b67455cabe18d055a4fda'},
})


# Exact ProductDelta coverage fixtures use synthetic queue descriptors and report state.
REVIEWED_SYNTHETIC_SOURCES.update({
    'tests/test_product_coordination.py': REVIEWED_SYNTHETIC_SOURCES.get('tests/test_product_coordination.py', set()) | {'e46d9550eb59b6b5158853c232e4111f24a27704e413b703d185be4095d860f4'},
    'tests/test_product_discovery_floor.py': REVIEWED_SYNTHETIC_SOURCES.get('tests/test_product_discovery_floor.py', set()) | {'39005754ba343523ea07cff5e3ed8eb50d13eebadc2fa18cf47491435013d633'},
})

# Numbered donation payment template. Review covers the exact blobs at these paths.
REVIEWED_SYNTHETIC_SOURCES.update({
    # Shared Delta publication state uses schema keys and reason codes.
    'src/delta_sync.py': REVIEWED_SYNTHETIC_SOURCES['src/delta_sync.py'] | {'3d627640f67c08078427677801d6d8bff760ba540873d1aba096c4b0dd6d15cf'},
    # MANUAL review handles schema labels and reads document values at runtime.
    'src/manual_receipts.py': REVIEWED_SYNTHETIC_SOURCES['src/manual_receipts.py'] | {'f02aeea75a89634d9fbec94bdce8fd2583633dd9400e7aa322ae16bfe9a3c702'},
    # Extractor field declarations and labels describe receipt metadata.
    'src/receipt_metadata_extractor.py': REVIEWED_SYNTHETIC_SOURCES['src/receipt_metadata_extractor.py'] | {'3a9ed6cb5060b2a4340f3ccd23e37a9d51db717ec0a5ad177730a94e59ed4b0f'},
    # Report column definitions and extraction arguments use schema keys.
    'src/receipt_summary.py': REVIEWED_SYNTHETIC_SOURCES['src/receipt_summary.py'] | {'b6ead8d009d109b7f0523abde9a3df10ffd7a1c5f7adfb092426fba6744fa181'},
    # The local queue uses metadata field names and verifies PDFs at runtime.
    'src/sync_state.py': REVIEWED_SYNTHETIC_SOURCES['src/sync_state.py'] | {'419b6dac877821ee63c9a8c55893209eef5c26c75a19e5ae71e7c5df323bd83b'},
    # Generated PDFs, identifiers, and mailbox addresses are synthetic fixtures.
    'tests/test_donation_payment_layout.py': {'ecee6e462a7d2bb334179fd971d3c4ae98e9fc205620ae7a98b3d44fe2b1495d'},
})

# Reviewed 2023 receipt recovery blobs. Secret checks still run on each file.
REVIEWED_SYNTHETIC_SOURCES.update({
    # Registry identity, provenance and receipt evidence are runtime field names.
    'src/association_correction.py': {'4fe3c6a58a22a076a1be7e46a59a618fae957db0e1d6467d45d8521a35e2a9fb'},
    # COMBINED uses workbook schema labels and persisted approval keys.
    'src/combined_report.py': REVIEWED_SYNTHETIC_SOURCES['src/combined_report.py'] | {'c7123a7f9c8e9f0e5dcce5c7bb5320297c1ddd3f747bb1941b4802e85384197b'},
    # Legacy receipt parsing defines field labels and token patterns.
    'src/legacy_receipt_layout.py': {'bfbae92ea564d18ffe38ad183c135cc6451f91ef2b8eae9eac994edea36b4feb'},
    # MANUAL retry reads receipt fields and stores runtime review keys.
    'src/manual_receipts.py': REVIEWED_SYNTHETIC_SOURCES['src/manual_receipts.py'] | {'e9fb8ff89d87df61c1be09f3d016c9e5632bb3376602b95bab05492b8b212c79'},
    # Extraction uses receipt labels and metadata field declarations.
    'src/receipt_metadata_extractor.py': REVIEWED_SYNTHETIC_SOURCES['src/receipt_metadata_extractor.py'] | {'ba5dd4b0a3b19c42d85a8d0b542ddc6819fa9962522b543d0d1251c0ce2dce3f'},
    # Report extraction passes schema fields to the existing renderer.
    'src/receipt_summary.py': REVIEWED_SYNTHETIC_SOURCES['src/receipt_summary.py'] | {'38ebd954d4085ad9978e8ec624b12ccdb52e3c75217704545451e1bf627e61e5'},
    # Sync uses source SHA keys, runtime field labels and review reason codes.
    'src/sync_state.py': REVIEWED_SYNTHETIC_SOURCES['src/sync_state.py'] | {'28a0b524a6ea9cdaa2acc10d358f03a4d234b013884ddd24711c8a2185e43d6c'},
    # The synthetic annual entrypoint fixture checks the active parser revision.
    'tests/test_annual_review_entrypoint.py': REVIEWED_SYNTHETIC_SOURCES['tests/test_annual_review_entrypoint.py'] | {'a0e54677cc4844d55af34874beb16fc4ee5f35d5047f321fabe949053dbd8717'},
    # Identifiers, names and receipt text are generated test fixtures.
    'tests/test_legacy_receipt_layout.py': {'7318a432bcdcb86a8a0a5a7cf521ae8abf902519f67a0c27acc163ff463f55ec'},
})

SANITIZED_TEXT = {'agent_loop/tasks/organization_cache.md': {'2eee4b737c6d8fcc6ad6bcc63466db342073468bac3e464aea3a182350baa5cd', 'a9120984e74b4fbade540d3127aaa6441f9877be7ebee3a3cdf1cbeabf79392d', 'b8d2a677655a1fc3e05ef36fa70ade8cd2c7371cd6b998ad0dfdd8f0b3ca8c6c'}, 'agent_loop/tasks/official_registry.md': {'f984b37df9462111d6f563b6cb3dae23e4d546fec181193cbe99ee558b5c9489'}, 'agent_loop/acceptance_ids.json': {'ecd82f5016ec4b60a80c4247a01bc14b325e38d30ae0419a39d03939c82d5e7b'}, 'docs/AGENT_LOOP_PRODUCT.md': {'bc165a585d87602ecd88ea7334ae2c74525e66fec89aaefe7d4aea8e8ecde132'}, 'docs/OFFLINE_ORGANIZATION_ENRICHMENT.md': {'557e532a51dc78a8b37081f94b731a75c2ebd34b45a1696f3ca7a94ea02e1545'}}
SANITIZED_TEXT.update({'docs/PHASE4.md': {'9f7d72a739cff94cb67e0b20fb73a606b57eee9c2c444b4529ab6118abd761ed'}})
PRIVATE_KEYS = frozenset(bytes.fromhex('6f7267616e697a6174696f6e73 7461785f65766964656e6365 617070726f76616c5f706572696f6473 64656e69616c5f706572696f6473 7265676973747279 7265636f726473 71756172616e74696e65 6f6666696369616c5f6e616d65 726567697374726174696f6e5f6e756d626572 7461785f66696c655f6e756d626572 65766964656e63655f736861323536 6163636573735f746f6b656e 726566726573685f746f6b656e 636c69656e745f736563726574 707269766174655f6b6579 646f6e6f725f6e616d65 646f6e6f725f6964'.replace(' ', '20')).decode('ascii').split())
OID_PATTERN = '(?:[0-9a-f]{40}|[0-9a-f]{64})'

# Exact reviewed synthetic screenshots. Any changed image requires fresh review.
SYNTHETIC_BINARIES.update({
    'ui/help/accounts.png': '489dcebd91bc58029213fe94076151a2be3e9bf9f502767c841d687200e55fc5',
    'ui/help/automation.png': '348700fff4d0d7149ceaa2765535dd8a78f1873e9e92526b961fbd8272323cdc',
    'ui/help/dashboard.png': 'b9f5ac2817f1d7a336e2d63fffb844799c1ea0de7a9f2f37811edb1311d4c827',
    'ui/help/delta.png': 'bc8b46026c9014c00e83f4112273ff0e9efec840c4e81b51c91a336d57dfff52',
    'ui/help/history.png': '0fa868a3ba89eb6c60ab325f51ef4a049f9f25ed4a9fd733c23416f7c9db107e',
    'ui/help/review.png': '562cf63d2776257947156173c6f6df8340e0a59689ff55bc6e5efbada7a3731d',
    'ui/help/scan.png': 'e4bccd454dd6560d47a98a56a7fc90c636393adc98e56ea63bc9c77d565731c6',
    'ui/help/submit.png': 'af2b151804fa720c71743434631379fd28602eededea9ccdf669222fe038a65d',
    'ui/help/upload.png': 'b5d9a73a062ea562e99942e789732f01e41e8f85518a1abca682cb2e3d56dcfb',
})
# Source uses operational field names. These exceptions are path and digest bound.
# The credential checks and content parsing still run before acceptance.
REVIEWED_SYNTHETIC_SOURCES.update({
    'ui/src/annual_baseline.py': {'5827d504b88515fc49751f2092cd361f935ae0df9bc50c125dcc336afd63145d'},
    'ui/src/association_correction.py': {'f229f795383214fc7cc0bdbe2eedec48eb320d46aff772dcb5c2eab09920c801'},
    'ui/src/automation.py': {'ecacf31c2af420ef76ec210ea5722196a36c3968e02ce41ec31b8378cbf5701e'},
    'ui/src/combined_report.py': {'c7123a7f9c8e9f0e5dcce5c7bb5320297c1ddd3f747bb1941b4802e85384197b'},
    'ui/src/delta_sync.py': {'ef3d7a04facb80d5cd60d93172baf14e824beb0acab522cb51a231ea86f07dd5'},
    'ui/src/installation.py': {'fe3635bdb0ab45f7ab0879af881d3110bf8a4c3fbf88077ce1a47b74fe0fe685'},
    'ui/src/legacy_receipt_layout.py': {'3e80b80a82c1427038a920a391a7f4fc0bce2001979408289d1446b45554a912'},
    'ui/src/logger.py': {'5bda4b00f4d44a1444e43a831e345a4e5849f3e6628588d6d3e6e11800601240'},
    'ui/src/manual_receipts.py': {'e9fb8ff89d87df61c1be09f3d016c9e5632bb3376602b95bab05492b8b212c79'},
    'ui/src/organization_cache.py': {'ff78f47e78237a609267bc04b63f5c719dc41eaab25eee0864e062761b7cff51'},
    'ui/src/organization_enrichment.py': {'d7c8e53e414d03bb2cea24779ddd29e942c10f4e76b763f0b7a05a2bbc663fec'},
    'ui/src/providers/gmail_auth.py': {'c0a020adee79ca766ba3c2e9bac45167af21b3a7faa9f49ce6f71643f6650597'},
    'ui/src/receipt_deduplication.py': {'d6dc4f9b56618bd25a840d0ec2b5c79cfde07f9a648c4f44da8c68602b98ecf6'},
    'ui/src/receipt_metadata_extractor.py': {'ce1f0b5cbfe1847b1c95ac37390fe65b177bdec90b6e82b5d1664f02e3e79f8a'},
    'ui/src/receipt_summary.py': {'38ebd954d4085ad9978e8ec624b12ccdb52e3c75217704545451e1bf627e61e5'},
    'ui/src/registry_csv.py': {'3459ab31a06c553d9ce1a3b1c9216791ec8aa67c162340a8d1ef08de7400ea8c'},
    'ui/src/registry_sync.py': {'63b9e28fa4433eea10dbb7b1364003ad91f1f22246fcf3d759f59bffdca50dbe'},
    'ui/src/report_layout.py': {'9782941d5f4b063ddb7410a43c37f80e26cc2e4f378bcc9904fc81c040e033d9'},
    'ui/src/section46.py': {'7c6394cd884f0b605892eebc8568bdcab19b82f853550fa8495de14bfc0cba0a'},
    'ui/src/section46_cli.py': {'6ff448360ccb7c96951a9482fa31eca554a1e8fe61e8fb97cd5d0a082a9c1f34'},
    'ui/src/section46_live.py': {'57f05c818e29321d56c2602824bd3513ce24d9a88036f0c05b7e9e4100b52a8d'},
    'ui/src/sync.py': {'9eadb2b68241e84c63ef5ed0cebaffe91a87f6396c0702badf65d4873b4d427e'},
    'ui/src/sync_review.py': {'60c5c1e80ff2e159cb7662b02df9bc275b317ec510db2d9a5b14d7708ec2f305'},
    'ui/src/sync_state.py': {'33f95258a44a95324d417a8bb88dde456b7a71d49c1ab81beb5b30c766bb547d'},
    'ui/src/sync_workbook.py': {'780a3a0500c9bcf4220fc1ac087ef24d99db13e0682ca9dd6a92eb302bd5f5aa'},
    'ui/src/user_scope.py': {'54f8e2dd7205d1a0a92cd2713c0e8dd92275a479793ba0c844e2f2ae5bf24407'},
    'ui/ui.js': {'bd9f48e83434bd6ccd9200b3b53dc187cb4df253cd24664872099f502d4818ef'},
    'ui/web_ui.py': {'d854e8a5ff702a27448acb0ae22be7e203da03c58557dce2bbf8a689c212af21'},
    'ui-tests/test_hardening.py': {'d8db98761059457aa0ee8f33b47e782350999588abc3d2760d42a91afa9d6987'},
})
# Only named UI entry points pass into normal text inspection.
UI_TEXT_PATHS = frozenset(('ui-tests/browser.cjs', 'ui/icon.svg', 'ui/install.cmd', 'ui/run.cmd', 'ui/start.cmd', 'ui/ui.html', 'ui/ui.js'))

def _marker(text):
    key = '["\\\']?(?:' + '|'.join(sorted(PRIVATE_KEYS)) + ')["\\\']?'
    pattern = '(?<![A-Za-z0-9_-])' + key + '\\s*(?::|=|>)' + '|<' + key + '(?=\\s|/|>)' + '|^[ \\t]*\\[\\[?\\s*' + key + '(?=\\s*[\\].])' + '|^[ \\t]*' + key + '\\s*\\.[\\w.-]+\\s*='
    if re.search(pattern, text, re.I | re.M):
        return True
    for line in text.splitlines():
        if line.lstrip().startswith('['):
            try:
                pending = [tomllib.loads(line)]
                while pending:
                    item = pending.pop()
                    if isinstance(item, dict):
                        if any((k.lower() in PRIVATE_KEYS for k in item)):
                            return True
                        pending.extend(item.values())
                    elif isinstance(item, list):
                        pending.extend(item)
            except tomllib.TOMLDecodeError:
                pass
            except RecursionError:
                return True
        if re.search('[,;\\t|]', line):
            cells = re.split('[,;\\t|]', line)
            if any((cell.strip().strip('"\'').strip().lower() in PRIVATE_KEYS for cell in cells)):
                return True
    return False

def _json(text):
    return json.loads(text, object_pairs_hook=lambda pairs: pairs, parse_constant=lambda value: (_ for _ in ()).throw(ValueError()))

def _inspect(value, depth=0):
    """Return (secret, operational, exhausted), including decoded strings."""
    if depth > 24:
        return (False, False, True)
    if isinstance(value, bytes):
        try:
            value = value.decode('utf-8-sig')
        except UnicodeError:
            return (False, True, False)
    if isinstance(value, str):
        secret = bool(SECRET.search(value))
        operational = value.lower() in PRIVATE_KEYS or _marker(value) or bool(re.search('(?<![A-Za-z0-9])[0-9]{9}(?![A-Za-z0-9])', value))
        try:
            decoded = _json(value)
        except (ValueError, RecursionError):
            return (secret, operational, False)
        if isinstance(decoded, str) and decoded == value:
            return (secret, operational, False)
        child = _inspect(decoded, depth + 1)
        return (secret or child[0], operational or child[1], child[2])
    if type(value) is int:
        return (False, 10 ** 8 <= value < 10 ** 9, False)
    if isinstance(value, dict):
        values = list(value.keys()) + list(value.values())
    elif isinstance(value, (list, tuple, set)):
        values = value
    else:
        return (False, False, False)
    secret = operational = exhausted = False
    for item in values:
        result = _inspect(item, depth + 1)
        secret |= result[0]
        operational |= result[1]
        exhausted |= result[2]
    return (secret, operational, exhausted)

def _check_blob(name, raw, mode):
    if not isinstance(name, str) or not isinstance(raw, bytes):
        return 'invalid_blob_input'
    path = PurePosixPath(name)
    if name in {'.githooks/pre-commit', '.githooks/pre-push'} and mode != '100755':
        return 'non_executable_hook'
    if mode not in {'100644', '100755'} or not name or name.startswith('/') or ('\\' in name) or any((ord(c) < 32 or ord(c) == 127 for c in name)) or any((p in {'', '.', '..'} for p in name.split('/'))) or any((part.lower() in PRIVATE_PARTS for part in path.parts)) or (path.suffix.lower() in PRIVATE_SUFFIXES) or path.name.lower() in {'migration-hashes.json', 'identity-crosswalk.json', 'mailbox.txt', '.installation'} or path.name.lower().startswith(('.env', 'credentials', '_'.join(('client', 'secret')), 'token')):
        return 'private_path_or_mode'
    if len(raw) > MAX_BLOB:
        return 'oversize_blob'
    if SECRET.search(raw.decode('latin-1')):
        return 'secret_or_binary_content'
    if name in SYNTHETIC_BINARIES:
        return None if hashlib.sha256(raw).hexdigest() == SYNTHETIC_BINARIES[name] else 'modified_synthetic_binary'
    if path.suffix.lower() not in TEXT_SUFFIXES and path.name not in SAFE_NAMES and name not in UI_TEXT_PATHS:
        return 'unrecognized_file_type'
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeError:
        return 'non_utf8_blob'
    if any((ord(c) < 32 and c not in '\t\r\n\x0c' for c in text)):
        return 'secret_or_binary_content'
    try:
        document = _json(text)
    except (ValueError, RecursionError):
        if path.suffix.lower() == '.json':
            return 'malformed_json_content'
        document = None
    secret, operational, exhausted = _inspect(text)
    for line in text.splitlines():
        result = _inspect(line)
        secret |= result[0]
        operational |= result[1]
        exhausted |= result[2]
    result = _inspect(document)
    secret |= result[0]
    operational |= result[1]
    exhausted |= result[2]
    tree = None
    if path.suffix.lower() == '.py':
        try:
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant):
                    result = _inspect(node.value)
                    secret |= result[0]
                    operational |= result[1]
                    exhausted |= result[2]
                if isinstance(node, ast.keyword) and node.arg and (node.arg.lower() in PRIVATE_KEYS):
                    operational = True
        except (SyntaxError, ValueError, TypeError, RecursionError):
            return 'unparseable_python'
    if secret:
        return 'secret_or_binary_content'
    if exhausted:
        return 'content_inspection_limit'
    digest = hashlib.sha256(raw).hexdigest()
    if digest in SANITIZED_TEXT.get(name, ()) or digest in REVIEWED_SYNTHETIC_SOURCES.get(name, ()):
        return None
    if path.suffix.lower() in {'.json', '.yaml', '.yml', '.toml', '.xml', '.txt'} and re.search('cache|evidence|credential', path.stem, re.I):
        return 'private_export_filename'
    if re.search('(?<![A-Za-z0-9])[0-9]{9}(?![A-Za-z0-9])', text):
        return 'unreviewed_identifier_content'
    scan_text = text
    for _ in range(8):
        scan_text = scan_text.replace('\\"', '"').replace("\\'", "'")
    if _marker(scan_text):
        return 'operational_text_content'
    if operational:
        return 'operational_python_literal' if tree is not None else 'operational_json_content'
    return None

def check_blob(name, raw, mode='100644'):
    """Return None or a bounded reason code; inspection failures block."""
    try:
        return _check_blob(name, raw, mode)
    except Exception:
        return 'content_inspection_failed'

def _validated_index(value):
    """Validate a hook-selected index; never substitute a different index."""
    if not isinstance(value, str) or not value or len(value) > 4096 or any((ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError('Invalid index selection')
    selected = os.path.abspath(value)
    info = os.lstat(selected)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('Invalid index file')
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
    fd = os.open(selected, flags)
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino) or opened.st_size < 32:
            raise ValueError('Invalid index file')
        header = os.read(fd, 12)
        if len(header) != 12 or header[:4] != b'DIRC' or int.from_bytes(header[4:8], 'big') not in {2, 3, 4}:
            raise ValueError('Invalid index header')
    finally:
        os.close(fd)
    return selected

def _audit(repo, *, history=False, extra_revisions=()):
    extra_revisions = tuple(extra_revisions)
    if extra_revisions and (not history):
        raise ValueError('Revisions require history audit')
    if any((not isinstance(rev, str) or re.fullmatch(OID_PATTERN, rev) is None or (not rev.strip('0')) for rev in extra_revisions)):
        raise ValueError('Invalid revision')
    inherited = os.environ.copy()
    selected_index = None
    if 'GIT_INDEX_FILE' in inherited:
        selected_index = _validated_index(inherited['GIT_INDEX_FILE'])
    env = {key: value for key, value in inherited.items() if not key.startswith('GIT_')}
    env.update({'GIT_NO_LAZY_FETCH': '1', 'GIT_TERMINAL_PROMPT': '0', 'GIT_OPTIONAL_LOCKS': '0', 'LC_ALL': 'C'})
    index_env = env.copy()
    if selected_index is not None:
        index_env['GIT_INDEX_FILE'] = selected_index

    def git(*args, allowed=(0,), index=False):
        result = subprocess.run(['git', '--no-replace-objects', '-C', str(repo), *args], check=False, capture_output=True, env=index_env if index else env, timeout=60)
        if getattr(result, 'returncode', None) not in allowed:
            raise ValueError('Git audit failed')
        if not isinstance(getattr(result, 'stdout', None), bytes):
            raise ValueError('Invalid Git output')
        return result.stdout

    def config_values(key):
        return git('config', '--local', '--get-regexp', key, allowed=(0, 1)).strip()
    top = git('rev-parse', '--show-toplevel').decode('utf-8').strip()
    if not top:
        raise ValueError('No work tree')
    repo = top
    if config_values('^extensions\\.partialclone$') or config_values('^remote\\..*\\.(promisor|partialclonefilter)$'):
        raise ValueError('Partial repository')
    if history and git('rev-parse', '--is-shallow-repository').strip() != b'false':
        raise ValueError('Incomplete history')
    checked = set()
    violations = set()
    count = 0

    def inspect(mode, oid, name, kind='blob'):
        key = (mode, oid, name)
        if key in checked:
            return
        checked.add(key)
        if kind != 'blob' or mode not in {'100644', '100755'}:
            violations.add('private_path_or_mode')
            return
        if re.fullmatch(OID_PATTERN, oid) is None:
            raise ValueError('Invalid object')
        size = git('cat-file', '-s', oid).strip()
        if not size.isdigit() or len(size) > 20:
            raise ValueError('Invalid object size')
        if int(size) > MAX_BLOB:
            violations.add('oversize_blob')
            return
        blob = git('cat-file', 'blob', oid)
        if len(blob) != int(size):
            raise ValueError('Inconsistent object')
        reason = check_blob(name.decode('utf-8'), blob, mode)
        if reason:
            violations.add(reason)
    entries = git('ls-files', '--full-name', '--stage', '-z', index=True)
    if entries and (not entries.endswith(b'\x00')):
        raise ValueError('Incomplete index listing')
    for entry in entries.split(b'\x00'):
        if not entry:
            continue
        meta, name = entry.split(b'\t', 1)
        mode, oid, stage = meta.decode('ascii').split()
        count += 1
        if stage not in {'0', '1', '2', '3'}:
            raise ValueError('Invalid index stage')
        if stage != '0':
            violations.add('unmerged_index')
            continue
        inspect(mode, oid, name)
    if history:
        for revision in extra_revisions:
            if git('cat-file', '-t', revision + '^{}').strip() != b'commit':
                violations.add('non_commit_push_target')
        if 'non_commit_push_target' not in violations:
            refs = git('for-each-ref', '--format=%(refname)').decode('utf-8').splitlines()
            head = git('rev-parse', '--verify', '--quiet', 'HEAD', allowed=(0, 1)).strip()
            roots = ['--all']
            if head:
                if re.fullmatch(OID_PATTERN, head.decode('ascii')) is None:
                    raise ValueError('Invalid HEAD')
                roots.append('HEAD')
            else:
                symbolic = git('symbolic-ref', '-q', 'HEAD').decode('utf-8').strip()
                if not symbolic.startswith('refs/heads/') or symbolic in refs:
                    raise ValueError('Unresolved HEAD')
            roots.extend(extra_revisions)
            commits = git('rev-list', *roots).decode('ascii').splitlines()
            for commit in commits:
                if re.fullmatch(OID_PATTERN, commit) is None:
                    raise ValueError('Invalid commit listing')
                listing = git('ls-tree', '--full-tree', '-r', '-z', commit)
                if listing and (not listing.endswith(b'\x00')):
                    raise ValueError('Incomplete tree listing')
                for entry in listing.split(b'\x00'):
                    if not entry:
                        continue
                    meta, name = entry.split(b'\t', 1)
                    mode, kind, oid = meta.decode('ascii').split()
                    inspect(mode, oid, name, kind)
    return {'status': 'blocked' if violations else 'passed', 'index_entries': count, 'violations': sorted(violations)}

def audit(repo, *, history=False, extra_revisions=()):
    """Audit index blobs and commit trees; failures return sanitized blocked results."""
    try:
        return _audit(repo, history=history, extra_revisions=extra_revisions)
    except Exception:
        return {'status': 'blocked', 'index_entries': 0, 'violations': ['repository_audit_failed']}

def _push_revisions(stream):
    protocol = stream.read(65537)
    if isinstance(protocol, bytes):
        protocol = protocol.decode('ascii')
    if not isinstance(protocol, str) or len(protocol) > 65536 or (not protocol.isascii()):
        raise ValueError('Invalid hook protocol')
    if protocol and (not protocol.endswith('\n')):
        raise ValueError('Invalid hook protocol')

    def valid_ref(ref):
        if not ref.startswith('refs/') or ref.endswith(('/', '.', '.lock')):
            return False
        return not any((c.isspace() or ord(c) < 32 or ord(c) == 127 or (c in '~^:?*[\\') for c in ref)) and (not any((x in ref for x in ('..', '@{', '//')))) and all((part and (not part.startswith('.')) and (not part.endswith('.lock')) for part in ref.split('/')))
    revisions = []
    for line in protocol.split('\n')[:-1]:
        parts = line.split(' ')
        if len(parts) != 4:
            raise ValueError('Invalid hook protocol')
        local, oid, remote, old = parts
        if re.fullmatch(OID_PATTERN, oid) is None or re.fullmatch('[0-9a-f]{' + str(len(oid)) + '}', old) is None or (not valid_ref(remote)) or (not (valid_ref(local) or local in {'(delete)', 'HEAD'} or re.fullmatch('[0-9a-f]{' + str(len(oid)) + '}', local))):
            raise ValueError('Invalid hook protocol')
        deleted = not oid.strip('0')
        if deleted != (local == '(delete)'):
            raise ValueError('Invalid hook protocol')
        if not deleted:
            revisions.append(oid)
    return tuple(dict.fromkeys(revisions))

class _ArgumentParser(argparse.ArgumentParser):

    def error(self, message):
        self.exit(2, 'Private-data guard: BLOCKED (invalid arguments)\n')

def main(argv=None):
    parser = _ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default='.')
    parser.add_argument('--history', action='store_true')
    parser.add_argument('--pre-push-input', action='store_true')
    args = parser.parse_args(argv)
    try:
        revisions = _push_revisions(getattr(sys.stdin, 'buffer', sys.stdin)) if args.pre_push_input else ()
        result = audit(args.repo, history=args.history or args.pre_push_input, extra_revisions=revisions)
    except Exception:
        print('Private-data guard: BLOCKED (repository could not be safely audited)')
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0 if result['status'] == 'passed' else 1
if __name__ == '__main__':
    raise SystemExit(main())

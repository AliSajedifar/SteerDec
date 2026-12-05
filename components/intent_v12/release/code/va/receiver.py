"""Unassigned admission and late binding through the published data-only consumer."""
import subprocess,sys
from pathlib import Path
from .common import ROOT,read,save,sha,require

# Restore the input producer's authenticated Python runtime in an isolated directory.
# A prepared Parser-B bundle pins the historical import name and exact source bytes.
from contextlib import contextmanager
import tempfile
import re

PARSER_RUNTIME_FILES = {'__init__.py': ('0011ae50266cc177ca5776f2e06b9ff40e34b78c3fa836a0c8d656049a6b98b0', '9750feb3283e5f0897d177a2b4e4a6ac6dca67885ad5393a05e971a25b5ce97c'),
 'benchmark_expansion.py': ('a476e0a327e727350e820aaa374eafd5df7e0a8ffdfa546786174e850ec52cfa',
                            'd445f949a0db0cde107314fb5855312142cd88b8830ae11e078e281de2dbf6fa'),
 'colab_runtime.py': ('76b3c51267a78567e0f578e359a3e454f816b34cd16837ca589729ce672175df', '76b3c51267a78567e0f578e359a3e454f816b34cd16837ca589729ce672175df'),
 'config.py': ('42da7a027568d697246011a998315a6835816585e73e403b69febf0f35e486b5', 'add61eb2c9666688a3e5ee57f4d789af34c041bef3d60505f38def0b0851f9c4'),
 'context_negative_memory.py': ('6a23e8091273d3d13acf4b8e06af3b99ff8395f2b8ac0d3231f84c8edf4b8a7a',
                                'eb974b343c4fec6af48258e3f9f9efdbd547b64fed6f2da50029d62173a1d1bf'),
 'explainability_evidence.py': ('6ea79ae8f6af6b1dc842e05049b8d4c44aa71f2a6259963ec69f476b1911a156',
                                'eee72043ad839756b00a0bc3164be0cffb9e9582ef7f96f0a18d2fbb49dcc218'),
 'explainability_gpu.py': ('e722fd122d44235e8ae4b584b79144b01d7800684d7f49dd50e52f8ca1b33466',
                           'e722fd122d44235e8ae4b584b79144b01d7800684d7f49dd50e52f8ca1b33466'),
 'explainability_offline.py': ('dbdbdcbdc4a8b69f8703c305dbd0d165d7ddcd69b7375ee80226ed9d05b2c69d',
                               '54396075c093c85dabb4fc1dbcee8a17492f1b62af280600e5cdbe78c837e92a'),
 'explainability_progress.py': ('c85579dcb0410ef1860fcaae6cd9d47b839aa86889710fa49ddb0b899d4a1539',
                                'c85579dcb0410ef1860fcaae6cd9d47b839aa86889710fa49ddb0b899d4a1539'),
 'explainability_records.py': ('adbfec09657dbf0793b58e6d801f14870308ae92d056dd1e76ac6d8f6f4e6706',
                               '9d35ffffe624e3837090755ca2ab6e544a601917ffeefe7093c17501c48f0ed2'),
 'explainability_reporting.py': ('822849b9f3fd2b3a77b4183bfdd690750b8f0fc81c640ff070158e2bd1abafeb',
                                 'ca9d6fdd2ae2f56b58cac718778337eb449c0393a59dbc672cf79796f40e0ec2'),
 'final_reference.py': ('c2f7387f0cb4ae2477edba190c4566b8625497ec1866ea0372a62a7a9d6e4030', '4530fe4ccfe50056c2651bd2222f7ade87baafb2b62c3b19b5f1bf96dc349931'),
 'final_reference_audit.py': ('03ed0dcebb8991a13c07d39638ee3ecf7c5e7b0c5c82f1a8118255d9831ebd6f',
                              'f7478a410368b82009f7ec0cf2af08c9143bdec930b3e532be0df98d6daec17a'),
 'focus_output_contract.py': ('24ca6f41b14c37a3a1593d4c864bf9f7aa5455372afe9a593a2e1ddd8f4424c1',
                              '24ca6f41b14c37a3a1593d4c864bf9f7aa5455372afe9a593a2e1ddd8f4424c1'),
 'frozen_six.py': ('1c2ac8fa55d6d4df35a81e2958ebaed4c99b137494c8456e4ba6c6a5613317f9', '49396f7fa5302926e9253150343cd9a209db971d34d8032232375ccefe5c3eef'),
 'grammar_bytes.py': ('6725e513f4d6ab019cfeb3bf37050dc0db61dc25cd7cc78f66949b3cd7bb07fb', '6725e513f4d6ab019cfeb3bf37050dc0db61dc25cd7cc78f66949b3cd7bb07fb'),
 'graph_reference.py': ('ba4a1ea86bb1e656726ddf477fb34ed00ae328ae144d6575a5e05f45d11c2a0b', 'ddfc45b65733598384dd0e335b8c2e2b0e5c65aa248430a30bc9bccee5bb5a42'),
 'graph_reference_delivery.py': ('c9aec8ff8971e80c32847690ff4a44c04f4ddf519c253c16d7272167897fcbda',
                                 'eb7b1c67f775456d6b2043d5ac73b6939a8aab04487b3b466b00810cee03cd00'),
 'history_row_view.py': ('e5f0799ddf27b0a6fc0af8410056f0967aa25ceef6828734c5e512ac1b8dba45',
                         'e5f0799ddf27b0a6fc0af8410056f0967aa25ceef6828734c5e512ac1b8dba45'),
 'java_text_blocks.py': ('a6b97a3df54c6ebd93a2920d19a687e1e5f9480c964ce83359b4dd16bbd3e12e',
                         'a6b97a3df54c6ebd93a2920d19a687e1e5f9480c964ce83359b4dd16bbd3e12e'),
 'llm.py': ('f6d61d37a0ff99d4480121262fd1dda5d6ce37ab38ac7ce3bb8a689948bdde8a', '96930b9d3e6c816cd5f6575a670d96d03c036279441528fa47f6cf61ef46e5f3'),
 'llm_focus_delivery.py': ('610b59e22c33537470e816961516fa09ef2896c6867f08b39d7c5196a9328f31',
                           '8112fd7b1a88f11dc47391aeeb4aba436208343a05cab90976428ec031d36aa5'),
 'llm_focus_interface.py': ('e3e3a31ca59fc0b1b6670efa7aab0d623652c788c9ca3a8e0afe726ba98ee5c9',
                            'e3e3a31ca59fc0b1b6670efa7aab0d623652c788c9ca3a8e0afe726ba98ee5c9'),
 'medium_capacity.py': ('0ba251e7b5974145016f25bb502364a504103ecf02aaa4e3db0f5116fc3d9a83', '0ba251e7b5974145016f25bb502364a504103ecf02aaa4e3db0f5116fc3d9a83'),
 'negative_focus.py': ('3c5a8aebb6c83e7a24940fab7bd6b12a3439672750d52e786bbb4b95c24779ab', '3c5a8aebb6c83e7a24940fab7bd6b12a3439672750d52e786bbb4b95c24779ab'),
 'negative_native.py': ('f6aefddd599118d267636e18e2fa8839023ec88b89bf512ed9dd89231f7a0562', '51f19a070b17fa2f439bd8515730cbedfa8867aec03962725f64c1c9e180bec8'),
 'pilot_baseline.py': ('b1d5937e81090a0e8921b3871a9c06b9244f067b13a10f8795a5d63c60353206', 'b1d5937e81090a0e8921b3871a9c06b9244f067b13a10f8795a5d63c60353206'),
 'pilot_contracts.py': ('580b41c3f48b67bd9359b5583e1854f7f178193bda12508ce1dc0d76f1d81dae', '580b41c3f48b67bd9359b5583e1854f7f178193bda12508ce1dc0d76f1d81dae'),
 'pilot_controller.py': ('b31f48fda229b64b409c165b882e43bf8aaffa64c59b0559bca2a47bff146929',
                         'b31f48fda229b64b409c165b882e43bf8aaffa64c59b0559bca2a47bff146929'),
 'pilot_evaluation.py': ('1b093d5a1b732f53476f6181eb2ab6a9cc708556b2375e7ad2ef112a8b1ac9a9',
                         '1b093d5a1b732f53476f6181eb2ab6a9cc708556b2375e7ad2ef112a8b1ac9a9'),
 'pilot_integrity.py': ('e54dd1f00d2db49fb18a9ab49a600008f1b946bbc52ea95a641cd257881c2066', 'e54dd1f00d2db49fb18a9ab49a600008f1b946bbc52ea95a641cd257881c2066'),
 'pilot_java.py': ('033efd3e592f4eee47275d42594f37f7f2e9301dce06c6fcb16b2fdb5e763252', '033efd3e592f4eee47275d42594f37f7f2e9301dce06c6fcb16b2fdb5e763252'),
 'pilot_journal.py': ('da6f639c3ef53be46abac5d7678b5c0901cfb0f54e2d3c22fd0ed89e9dc126fc', 'da6f639c3ef53be46abac5d7678b5c0901cfb0f54e2d3c22fd0ed89e9dc126fc'),
 'pilot_metrics.py': ('ce37d64a5d636da44262c02ab0ca655442c3ac56f6ce74424e312cacb05eed51', 'ce37d64a5d636da44262c02ab0ca655442c3ac56f6ce74424e312cacb05eed51'),
 'pilot_model_replay_provider.py': ('f5209b5515f11bbdd51d2a169cd640a0a8bb2f3c46ada66b6a076eb5e1fdb4da',
                                    'f5209b5515f11bbdd51d2a169cd640a0a8bb2f3c46ada66b6a076eb5e1fdb4da'),
 'pilot_ollama.py': ('9107e8812aa91f4abf889726da8fd63b526c72afd67e6e56516e9a8135c82a61', '9107e8812aa91f4abf889726da8fd63b526c72afd67e6e56516e9a8135c82a61'),
 'pilot_paired.py': ('1e5860ec8c088390de816eb31c49046235b7e0a45cc15cd920227a4372d780a8', 'eb97632670400844e016592f24cc87af422f46db117d266b8887dd714923b79d'),
 'pilot_pipeline.py': ('4d7556f860c6f4c5cac183c55dbeda8117f9343d87253e04e8025926edd95d82', '4d7556f860c6f4c5cac183c55dbeda8117f9343d87253e04e8025926edd95d82'),
 'pilot_prompts.py': ('88f2322b2116d95f014153ce76dbf2e6b5b197df588255534c9c91f8e7b8f20b', '88f2322b2116d95f014153ce76dbf2e6b5b197df588255534c9c91f8e7b8f20b'),
 'pilot_proposals.py': ('d2ae8635140715cd1b1a3616e945aeafe708084a0e395c3177d4ad9c74ab937d', 'd2ae8635140715cd1b1a3616e945aeafe708084a0e395c3177d4ad9c74ab937d'),
 'pilot_readiness.py': ('c3e3b7dfbdcee06d3165d90bbbfa41c985fd2e42f3d5763715d88aaa2d6c0e81', 'c3e3b7dfbdcee06d3165d90bbbfa41c985fd2e42f3d5763715d88aaa2d6c0e81'),
 'pilot_reference.py': ('6e6ed0419c20bcf41ced0c0c6a16d547f6e2d8a3d95c621d1fde7e3f8fa3a33e', '6e6ed0419c20bcf41ced0c0c6a16d547f6e2d8a3d95c621d1fde7e3f8fa3a33e'),
 'pilot_replication.py': ('fdd9292e2820bee99e1f60b1ad75cbfa0e0dd73ab6e8c3ed71c533d2044be313',
                          'b4516bf89b249908b9ada18d555c598b265aba4460acc6df7ec239a4df823c65'),
 'pilot_response_contract.py': ('dedbeccd33cbb7cfc2754dbd1d86440c27ddce9572417d67c8463076697254ec',
                                'dedbeccd33cbb7cfc2754dbd1d86440c27ddce9572417d67c8463076697254ec'),
 'pilot_runtime.py': ('3832936fe77ee28ae8de240b8880039fcdc1a8ceadf751455cf1e29f18948aaa', '3832936fe77ee28ae8de240b8880039fcdc1a8ceadf751455cf1e29f18948aaa'),
 'pilot_sources.py': ('f9d2d20f8f35af4d11257f956b99d24da03893a37ed0b98f49f3c01ee6072762', 'f9d2d20f8f35af4d11257f956b99d24da03893a37ed0b98f49f3c01ee6072762'),
 'pilot_text.py': ('5328199f483723f9e9569225473a18ac9806deef6b99def33d0c34d036192e20', '5328199f483723f9e9569225473a18ac9806deef6b99def33d0c34d036192e20'),
 'pilot_treatment.py': ('3cc27da378e994ff9022abc31b4d8d4ca5289911c5f8c43d0add6c4bfcdb7871', '407ef8e516fede488dcd12a7906685e0b7e2af6dd756de5aee8de690b207a21d'),
 'pilot_v2_interface.py': ('ab0c5e1152c24730eddaef876db0a043be05093528043c7d63a7a5ad0173a34d',
                           '4a3458ac8f51d198911283c9dae0a079fd1ba1aad3a864f40624fe04b8dc0a27'),
 'pilot_v2_legacy_prompts.py': ('37bfcd986fe1aac8263ad5538e7e4fcd738fd47068620a13b23462193e0c40ff',
                                '37bfcd986fe1aac8263ad5538e7e4fcd738fd47068620a13b23462193e0c40ff'),
 'pilot_v2_opportunity.py': ('2a4f86cfa9f083b3d22d72cb4039966ce57012113c8dfcf16da0edbef3286c10',
                             '81fb083dea31b4e75a5db062fef1d256166eabb6266b04c77ceda60d2eab6ddd'),
 'pilot_v2_prompts.py': ('64b0be41398c2908167bf42d1d73925fc88e7c3019b3e04e446ded200580a99c',
                         '64b0be41398c2908167bf42d1d73925fc88e7c3019b3e04e446ded200580a99c'),
 'pilot_v2_protocol.py': ('e4a37b4305f8ce5179f9effe80212ae8684e2b90b93bff874940f301c8606362',
                          '5b2e632fe822f83fa3f200826e52a2f898984d226d73a31504089bc8deea6956'),
 'postrun_capture.py': ('02c3402316c567713282d4189c3f79e3d44aad7ed23e3f22fb817090e62466ff', '02c3402316c567713282d4189c3f79e3d44aad7ed23e3f22fb817090e62466ff'),
 'postrun_evaluation.py': ('86fbe25d9d394e97b0ee5fb9c9335beaf3f521b6397bed4ff1d6e48e65506b6c',
                           '86fbe25d9d394e97b0ee5fb9c9335beaf3f521b6397bed4ff1d6e48e65506b6c'),
 'postrun_lexical.py': ('ae89062492a7f0f4fd49192222e9f7d64cd5fcf1d88442e404a081203ec51220', 'fa6da07cbdeb6a08f7610efe7a201065f878332bf7ca8b2752a2f78f1ddfefb9'),
 'postrun_lexical_report.py': ('c352694af44b3491bb56f257796d6f2298b3868ad483d56a678cf78a14be943d',
                               'c352694af44b3491bb56f257796d6f2298b3868ad483d56a678cf78a14be943d'),
 'postrun_report.py': ('271d5b224615035dc3cc8a1c863a5dfd3f6f34bd27834e65bd0dd275c7834004', '271d5b224615035dc3cc8a1c863a5dfd3f6f34bd27834e65bd0dd275c7834004'),
 'pre_reservation.py': ('40e00625c0f4b15967978e813004cdcaf5ee6e716b6278d59789749ab36f58d5', '40e00625c0f4b15967978e813004cdcaf5ee6e716b6278d59789749ab36f58d5'),
 'preparation.py': ('0fb28fd3e5954f771e592bcf48a1fc8e7e9c2fdf602a26f07cf01156c7ba84ec', '0fb28fd3e5954f771e592bcf48a1fc8e7e9c2fdf602a26f07cf01156c7ba84ec'),
 'search.py': ('1457edd803156cb2118b6b4cfcf6004081f3652b81832448d28e583403711095', '1457edd803156cb2118b6b4cfcf6004081f3652b81832448d28e583403711095'),
 'uniform_six.py': ('da82642b601e66eee0184f1a86c629d5cb882e2924cde067dd80e9ab12be5999', '18762da0f9c47de3b34f300449c43e7523690fd414e4e8f7d9d9d1dcde76b76c'),
 'v3_contract.py': ('22e97268c55fdd98da1bb8159240d10f24e03dda23ab305dd181ed1b99336561', '18aa3a78193f654e89089d9e071b3ece004ab94312fc0821e3cdd800fd1ee1f4'),
 'v3_engine.py': ('fadc729c39135fb7579a67b2edceae49876ec6998d06a349eb2d8ccec2762177', 'fff2e245a43f9fe472a529e5a04ddd9dbaaaade31b3749a04aae6e2589c64fb1'),
 'v3_episode.py': ('9d78aa8d223ce1731fbb5cca40a46abc68874b43d39f69822a524e3ab3f8135a', '9d78aa8d223ce1731fbb5cca40a46abc68874b43d39f69822a524e3ab3f8135a'),
 'v3_episode_protocol.py': ('7354e9f54c7853eae35c7b34ed722557836a0b7dce1cc847f67e619eaa1f62d8',
                            'e10717a9eccc49a7978040972aa27e18a94ef9a11360bcc2819a1cb1d94e2a49'),
 'v3_episode_provider.py': ('fadb918b65f3df3f7b6040551250d2e2d2dfbbed263919db1c5289f2107f59e0',
                            'fadb918b65f3df3f7b6040551250d2e2d2dfbbed263919db1c5289f2107f59e0'),
 'v3_focus.py': ('efa339af87be6828f98740970cd089ddf63cf4d763cd0a09f4a83adccb103272', 'efa339af87be6828f98740970cd089ddf63cf4d763cd0a09f4a83adccb103272'),
 'v3_focus_artifacts.py': ('cf4a8a401a4456171172db1fde8131768b4adb183e31cf772ad7684d1f64586c',
                           'd5001b75e04e62f62a729c7fe35ad920da3e12569ce3b24c27164e89af8529c7'),
 'v3_focus_bundle.py': ('c1a0a5bc4c401de327d09c84e6175a444904f9ccfa28ba8b5e9ac63b84e0ccd2', '74c4e80837618d98549dcd3d03db8a7fa83c1f06b622b08eaf1cec5f0a178ba1'),
 'v3_focus_cache.py': ('64ca39b9834484e060c4d63728b059aefc40fa3ec4b42039e6229932d191fae5', '452362428ab81d9c6257a9f2f7a6b6aedee0fd1dfee6c7d74e754eae7fbf9c18'),
 'v3_focus_colab.py': ('e5e3ab76de88a65c7448cffd49d000f477fc90681613bdffb012ab8bf4b976b6', 'e5e3ab76de88a65c7448cffd49d000f477fc90681613bdffb012ab8bf4b976b6'),
 'v3_focus_provider.py': ('99895219db2d7c70fff57f5da12d8e28b475f962a0955ce9697a0b1401e91236',
                          '99895219db2d7c70fff57f5da12d8e28b475f962a0955ce9697a0b1401e91236'),
 'v3_focus_public.py': ('8e87700e16d09f940a5a25eb1f0deceddde7b205a10537f26c7c9446f42ccfd2', '9bc1dc63a9f960d9b7972d78a14a7ac8dd65a7a75d6046023754f80344c78ef2'),
 'v3_focus_runner.py': ('4c99243336419237a88e6f887ac178b4b64d4724135d6ff243c250521c2c4e6b', '4c99243336419237a88e6f887ac178b4b64d4724135d6ff243c250521c2c4e6b'),
 'v3_fqn_initialization.py': ('db68081f0c27989da33410517b03bbe450f3806dc47ee4ede9f899fe8603e489',
                              'db68081f0c27989da33410517b03bbe450f3806dc47ee4ede9f899fe8603e489'),
 'v3_journal.py': ('90553980ba5a883e46e6a9da0c87b0273206f8ea0d1fa37f24e6b01d8723c887', 'c6262180c681e2ac140e7efb42bfe68a71d9814ec8fa74284d7f3d2f7c2d9052'),
 'v3_legacy_fingerprints.json': ('c9770f235f6d8705be969972dae37d3100cf054e872cfd9c0567c7e57c6ffa71',
                                 'e396e751f66ed1b630047dbf756778d60731006c12a978f1a4b13c48ae287298'),
 'v3_shadow.py': ('82d51fae5bb63c011344d11249ef0cf16c8f96945a9e179bca346f8b1066a6e0', 'ec82c66690bde409371162d3bc118f3df59246565c7cf6de1a3f0bb9aae953bc'),
 'v3_turbomq.py': ('067d4446e9041bf79288cccfb1a92f6a3ec12daf1617d0768448b64a4c97815f', '86acbb85f67c0cd6d305d6c2ce966e57cae8b3420c8c47491aab053b19b3ce33'),
 'verifier_refinement.py': ('220b1ea1906d6ea297d3e475abda62878c449eacbe7089dd4790acd91f89726b',
                            '3b746ec738b650a1c03e1c51d02e93541cc8b31542a6bb11c4e476501a5a85c4'),
 'vgr_assessment.py': ('65746927b4fbe07635ae6fd29e26a7de6c66921c875f52743007be9561ff63d8', '65746927b4fbe07635ae6fd29e26a7de6c66921c875f52743007be9561ff63d8'),
 'vgr_coverage.py': ('d04120b95be02fa23b7961a838ad1011f38aa0999a8447b1756f2fe38a3ceb46', 'd04120b95be02fa23b7961a838ad1011f38aa0999a8447b1756f2fe38a3ceb46'),
 'vgr_decision_view.py': ('9d094f62e8747d2b6884ef7651bfb3cb1e4cdc58e8deeba484c944293dbdd329',
                          'c1d045f1e45c2e0dd9ea157be1e213f77c090be3835e886a14dd51f141abb38d'),
 'vgr_evidence_first.py': ('fa1e492357eccf7d8ba6a04dd7a11e10fc5adce534a6314504c00ad7f69cd37d',
                           'fa1e492357eccf7d8ba6a04dd7a11e10fc5adce534a6314504c00ad7f69cd37d'),
 'vgr_evidence_policy.py': ('174be1529e685073911c80080e8283cce1e413e90a9b1754d2d6e75d85f4f21a',
                            '7be8121a8bf5a62a76bf23af7f2de343b3b14fdc027afaf4365586fafbcf650d'),
 'vgr_evidence_view.py': ('c4cdb74e08677ec2de3a4b4af42a2741a3508863760f4a53744d0092607ea85f',
                          'c4cdb74e08677ec2de3a4b4af42a2741a3508863760f4a53744d0092607ea85f'),
 'vgr_exploration_aids.py': ('65f4e0019c9fcfedb00b78f9d4066ee3f9507b1e1425a0bd4a0df90c7d7ca9da',
                             '65f4e0019c9fcfedb00b78f9d4066ee3f9507b1e1425a0bd4a0df90c7d7ca9da'),
 'vgr_feedback.py': ('d464010d55258a567185f3d0d2c9d06c1ed4fabf5934201bd707e8cfa47db023', 'd464010d55258a567185f3d0d2c9d06c1ed4fabf5934201bd707e8cfa47db023'),
 'vgr_import.py': ('78992e2b24e7c9dde9f63d10ce93d3e1a4671bd7134654f3e13e793668cde0c7', '2cc5564a973fcde7bcfae537004eccf957a62ef32c6310d50c2d0543099a7b4d'),
 'vgr_instruction.txt': ('5b2ba4c5089142716c3e5afcfa513f9e23a5a182fb8d8609f090a665513bd4b8',
                         '5b2ba4c5089142716c3e5afcfa513f9e23a5a182fb8d8609f090a665513bd4b8'),
 'vgr_native_reuse.py': ('8afced0d22c40c9032fa5185ab15a331d177eb14dd2cccde721d8a03176028e4',
                         '8afced0d22c40c9032fa5185ab15a331d177eb14dd2cccde721d8a03176028e4'),
 'vgr_observation.py': ('04328115fcf97b6832eed81a4488015eef12641eaca74704eda4de8d31ec8905', '04328115fcf97b6832eed81a4488015eef12641eaca74704eda4de8d31ec8905'),
 'vgr_support_contrast.py': ('07fad60bde1263f9c0e2cbeee1ef289d2b753f6603579774fc447a6d38d7f25d',
                             'ca76db2718ee6fa3c51492e2b88e60ed6ca1b92c1f04de47448045e53fa1634f'),
 'weighted_episode.py': ('582d193dec864ef537268f1c099014e5a4c17ccc9817ff2593c37bf7ebbed084',
                         '582d193dec864ef537268f1c099014e5a4c17ccc9817ff2593c37bf7ebbed084'),
 'weighted_episode_protocol.py': ('3eb60c2e447087ca0c360e70740e7cace038d45f75f62ae78f76173bd89a5730',
                                  '98a3d770dc9b0e8d92e7c8ea9d9822aa5882b899fd97f94abbe9a19f7ec2ef20'),
 'weighted_episode_public.py': ('6d843740ad5d0b37f94bae679a46de60bc92611b40669e41908f6ce56084f27e',
                                '6d843740ad5d0b37f94bae679a46de60bc92611b40669e41908f6ce56084f27e'),
 'weighted_pair_bundle.py': ('617d5b2f3b3093fe9b07ef0eb2ef6b039fd5a0e8c85a4acc95dcac11cb0da265',
                             'dc9b814ee3fb41da41cac4146865974c572babbefe61d0b19e4f7b25fe837570'),
 'weighted_pair_colab.py': ('db805a3a6afd14f74f652cf2bdd84516c4a474a24f0ba1283ed11682a7691f69',
                            'db805a3a6afd14f74f652cf2bdd84516c4a474a24f0ba1283ed11682a7691f69'),
 'weighted_pair_export.py': ('0ed131facd86dda15b06fdb3d14c1e7e7f430933a766a1a7b6dc94665aeef4be',
                             '0ed131facd86dda15b06fdb3d14c1e7e7f430933a766a1a7b6dc94665aeef4be'),
 'weighted_pair_report.py': ('37d1478d3e6e4d9e1516c2ba83d1ee9481478678b66b3bcd4157c2f20fdf2fd9',
                             '37d1478d3e6e4d9e1516c2ba83d1ee9481478678b66b3bcd4157c2f20fdf2fd9'),
 'weighted_pilot.py': ('1413c2e9aaf031c69250296b27a85fae6c5db9c4a49652dab6e521e04d804b09', '1413c2e9aaf031c69250296b27a85fae6c5db9c4a49652dab6e521e04d804b09'),
 'weighted_representation.py': ('c1879c9a2f192433e1a925a89b70548f5ddb8103737dbb6393faeab53276766b',
                                'aef8f7b023511fedfe317e4ec7733722fd17c2b80e1c9460af71b676d1d14615')}
PARSER_HASH_SUBSTITUTIONS = {'2a4f86cfa9f083b3d22d72cb4039966ce57012113c8dfcf16da0edbef3286c10': '81fb083dea31b4e75a5db062fef1d256166eabb6266b04c77ceda60d2eab6ddd',
 'e4a37b4305f8ce5179f9effe80212ae8684e2b90b93bff874940f301c8606362': '5b2e632fe822f83fa3f200826e52a2f898984d226d73a31504089bc8deea6956'}

def original_runtime_member(runtime, name):
    if name not in PARSER_RUNTIME_FILES or Path(name).name != name:
        raise ValueError('Unknown Parser-B runtime member: ' + name)
    content = (Path(runtime) / 'steerdec' / name).read_bytes()
    target_hash, original_hash = PARSER_RUNTIME_FILES[name]
    if sha(content) != target_hash:
        raise ValueError('SteerDec compatibility source changed: ' + name)
    if name == 'vgr_import.py':
        content = content.replace(b'    from va.receiver import migrate_cold_snapshot\n    snapshot = migrate_cold_snapshot(snapshot)\n', b'')
    if name == 'weighted_episode_protocol.py':
        content = content.replace(b'    from va.receiver import migrate_cold_input\n    value, _ = migrate_cold_input(value)\n', b'')
    for current, original in PARSER_HASH_SUBSTITUTIONS.items():
        content = content.replace(current.encode(), original.encode())
    for current, original in [('STEERDEC_PROVIDER_DATA','B6_RC_DATA'),
                              ('STEERDEC_MAIN_REPETITION_SEED','VA_MAIN_REPETITION_SEED'),
                              ('SteerDec','VeriArch'), ('STEERDEC','VERIARCH'), ('steerdec','veriarch')]:
        content = content.replace(current.encode(), original.encode())
    if sha(content) != original_hash:
        raise ValueError('Parser-B historical byte identity mismatch: ' + name)
    return content

def original_text_digest(runtime, name):
    return sha(original_runtime_member(runtime, name).decode('utf-8').replace('\r\n','\n').encode())

@contextmanager
def parser_runtime(runtime):
    if not (runtime / 'steerdec').is_dir():
        # An explicitly supplied predecessor is verified by the input's own consumer.
        yield runtime
        return
    with tempfile.TemporaryDirectory(prefix='steerdec-parser-b-') as scratch:
        root = Path(scratch)
        package = root / 'veriarch'
        package.mkdir()
        for name in PARSER_RUNTIME_FILES:
            (package / name).write_bytes(original_runtime_member(runtime, name))
        yield root


def migrate_cold_input(value):
    """Authenticate an original Parser-B cold bind before deriving the current contract."""
    from copy import deepcopy
    from steerdec.v3_contract import CONTEXT_SCHEMA, V3Contract, context_from_record, _SPEC_FIELDS
    from steerdec.v3_journal import implementation_record
    from steerdec.v3_turbomq import fingerprint
    from steerdec.weighted_episode_protocol import load_input
    import json
    if value['original']['context']['schema_version'] == CONTEXT_SCHEMA:
        return value, None
    require(value['original']['context']['schema_version'] == 'veriarch-v3-frozen-derived-metrics-v1',
            'UNRECOGNIZED_COLD_CONTEXT')
    # Run the reviewed input reader under its own module name and interpreter path.
    reader = """import json,sys
sys.path.insert(0,sys.argv[1])
from veriarch.weighted_episode_protocol import load_input
from veriarch.v3_turbomq import fingerprint
v=json.load(sys.stdin)
contract,parent=load_input(v)
print(json.dumps(dict(binding=dict(P0_state_id=parent.state_id,contract_hash=contract.contract_hash,
    input_hash=fingerprint(v),preparation_id=parent.preparation_id,weighted_context_id=contract.graph.context_id),
    Q=str(contract.progress_order(parent)))))
"""
    with parser_runtime(ROOT/'consumer_runtime') as runtime:
        result=subprocess.run([sys.executable,'-I','-B','-c',reader,str(runtime)],input=json.dumps(value),
                              capture_output=True,text=True,encoding='utf-8',timeout=120,check=True)
    predecessor=json.loads(result.stdout)
    current=deepcopy(value)
    old=current['original'];context=old['context']
    context['schema_version']=CONTEXT_SCHEMA
    context['evidence_sha256']=fingerprint({k:v for k,v in context.items() if k!='evidence_sha256'})
    base=V3Contract(context_from_record(context),**{k:old['contract'][k] for k in _SPEC_FIELDS})
    old['contract']=base.to_dict()
    old['source_implementation']=implementation_record(base)
    current['weighted_graph']['old_evidence_sha256']=base.evidence_sha256
    contract,parent=load_input(current)
    require(parent.state_id==predecessor['binding']['P0_state_id'] and str(contract.progress_order(parent))==predecessor['Q'],
            'COLD_BIND_OWNER_OR_OBJECTIVE_DRIFT')
    return current,predecessor

def migrate_cold_snapshot(snapshot):
    from copy import deepcopy
    from steerdec.weighted_episode_protocol import load_input
    from steerdec.v3_turbomq import fingerprint
    value,old=migrate_cold_input(snapshot['input'])
    if old is None:return snapshot
    require(not snapshot['own_records'] and snapshot['start']['original_arm_binding']==old['binding']
            and snapshot['start']['parent_Q']==old['Q'],'AUTHENTIC_FRESH_PARSER_B_ROOT_REQUIRED')
    current=deepcopy(snapshot);current['input']=value
    contract,parent=load_input(value)
    current['start']['original_arm_binding']=dict(P0_state_id=parent.state_id,contract_hash=contract.contract_hash,
        input_hash=fingerprint(value),preparation_id=parent.preparation_id,weighted_context_id=contract.graph.context_id)
    return current


def selected(index,subject):
    rows=[x for x in read(index)['subjects'] if x['subject_id']==subject]
    require(len(rows)==1 and rows[0].get('publication',{}).get('status')=='PUBLISHED','FINALIZED_PUBLICATION_REQUIRED')
    return Path(rows[0]['descriptor'])

def profile(descriptor,*,view):
    descriptor=Path(descriptor);root=descriptor.parent
    d=read(descriptor)
    require(d['schema']=='veriarch-java-b-input-v1','PARSER_B_DESCRIPTOR_REQUIRED')
    return dict(schema='steerdec-consumption-profile-v1',descriptor_sha256=sha(descriptor.read_bytes()),
        manifest_sha256=sha((root/'manifest.json').read_bytes()),input_id=d['preparation_id'],
        receiver='va.receiver.admit',renderer='va.evidence.assemble',view=view,
        receiver_sources={p.name:sha(p.read_bytes()) for p in sorted((ROOT/'va').glob('*.py'))},
        compatibility_runtime=read(root/d['roles']['runtime_binding']),
        publication_rewritten=False,complete_store_preserved=True)

def invoke(descriptor,receipt_dir,command,*,runtime_root=None,configuration=None,assignment=None):
    descriptor=Path(descriptor).resolve();folder=Path(receipt_dir);folder.mkdir(parents=True,exist_ok=True)
    runtime_root=Path(runtime_root or ROOT/'consumer_runtime').resolve();d=read(descriptor)
    output=folder/(command+'.json')
    args=[sys.executable,'-I','-B',str(descriptor.parent/d['roles']['consumer']),command,
          '--input-dir',str(descriptor.parent),'--runtime-root',str(runtime_root),'--output',str(output)]
    if command=='bind':
        save(folder/'configuration.json',configuration);save(folder/'assignment.json',assignment)
        args+=['--configuration',str(folder/'configuration.json'),'--assignment',str(folder/'assignment.json')]
    require(not output.exists(),'CONSUMER_RECEIPT_ALREADY_EXISTS: use verified saved output or a fresh receipt directory')
    with parser_runtime(runtime_root) as compatible:
        args[args.index('--runtime-root') + 1] = str(compatible)
        done=subprocess.run(args,capture_output=True,text=True,encoding='utf8',timeout=600)
    receipt=dict(command=args,returncode=done.returncode,stdout=done.stdout,stderr=done.stderr,
                 descriptor_sha256=sha(descriptor.read_bytes()),runtime_root=str(runtime_root),data_only=True)
    save(folder/(command+'-receipt.json'),receipt)
    require(done.returncode==0,'DATA_CONSUMER_FAILED:'+done.stderr[-4000:])
    result=read(output);receipt['output_sha256']=sha(output.read_bytes());save(folder/(command+'-receipt.json'),receipt)
    return result,receipt

def admit(descriptor,receipt_dir,*,runtime_root=None):
    result,receipt=invoke(descriptor,receipt_dir,'load',runtime_root=runtime_root)
    require(result['status']=='LOADED_UNASSIGNED' and result.get('chosen_k') is None,'UNASSIGNED_DATA_PREFLIGHT_REQUIRED')
    return dict(status='DATA_READY',P0=None,chosen_k=None,data=result,consumer_receipt=receipt)


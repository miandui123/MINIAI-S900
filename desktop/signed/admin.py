#!/usr/bin/python3
"""Install the S800 v1.1 desktop changes in the desktop mount namespace."""
import fcntl, hashlib, json, os, runpy, subprocess, sys
from pathlib import Path
from xml.etree import ElementTree

BASE=Path('/opt/s800-desktop-v11')
OLD=Path('/opt/s800-desktop-v1')
MANAGER=Path('/opt/m6-accel/bin/deploy.py')
SHELL=Path('/opt/m6-shell/shell.py')
RC=SHELL.parent/'rc.xml'
CHOOSER=Path('/opt/sogou/chooser.py')
LINK=Path('/usr/local/share/applications/s800-guide.desktop')
BUDDY=Path('/opt/workbuddy/start')
DESKTOP=SHELL.parent/'bin/xfdesktop-m6'
SERVICES=Path('/usr/local/share/dbus-1/services')
EXTRA={Path('/usr/local/bin')/name:BASE/'look/bin/thunar' for name in ('thunar','Thunar')}
for name in ('org.xfce.Thunar','org.xfce.FileManager','org.freedesktop.FileManager1'):
    EXTRA[SERVICES/(name+'.service')]=BASE/'look/services'/(name+'.service')
MOTION={
    Path('/opt/m6-accel/session/bin/labwc'):0o755,
    Path('/opt/m6-accel/before/release-core.sha256'):0o644,
    Path('/opt/m6-shell/M6-Light/openbox-3/themerc'):0o644,
    Path('/opt/m6-shell/menu.css'):0o644,
    Path('/opt/m6-shell/desktop.css'):0o644,
}
TRACKED=(SHELL,BUDDY)
ENGINE=Path('/opt/sogou/engine.py')
DISPLAY_TOOL=Path('/usr/local/bin/r5s-display-settings')
INTEGRATIONS={Path(k):v for k,v in {'/opt/miniai-store/store_route.py': 420, '/opt/miniai-store/client.py': 420, '/opt/miniai-store/vendor_workspace.py': 420, '/opt/miniai-store/wps_store_launch.py': 420, '/opt/m6-shell/bin/m6-switch': 493}.items()}
DIRECT=(*INTEGRATIONS,ENGINE,DISPLAY_TOOL,RC,CHOOSER,LINK,DESKTOP,*EXTRA,*MOTION)
FILES={**INTEGRATIONS,ENGINE:0o755,DISPLAY_TOOL:0o755,SHELL:0o755,BUDDY:0o755,RC:0o644,CHOOSER:0o755,DESKTOP:0o755,**MOTION}
# Verified file hashes for upgrades from S800 desktop 1.1.7.
V117={
    "chooser.py": "9b78e4f091b65d2499f0eb449edf162caa3c5d9de2a20c991ee21cc8b7bea384",
    "desktop.css": "015c54d437015f3bb3cfe408a2c3bfc4b7d659d75be96550e0db5aa4877cc4ee",
    "labwc": "41fc017499f83d03c0519e5b7ed52bf070e83d1d421a2626d184e508cdfd6460",
    "menu.css": "914c6f0d04d46e3e9f68ba40a779aade6cd01ab8f55a8d5fc129251e062fec18",
    "rc.xml": "3a9be2872384a3213697d76b13c455d2745f2a4562a0e582f1c48f16659c178f",
    "release-core.sha256": "d3b691da896cf52f75c4feec5129a0005f2ca85ba013ac7acb6f35846e255f85",
    "shell.py": "e745b9e68066abd50e7911c0760eed337774a1e60845d901ac1a71a74acd8b09",
    "start": "cb3cbb489c7691c6b933435d34dbe635eafe50501c74af202b0a832adab09d7f",
    "themerc": "7725df4b51587b05426432dc3451657ec53dc673c86cbc5d053c88d10403ac8a",
    "xfdesktop-m6": "8fe3306e611a3d4f6d2889223c871da5a379334dcab9d4a6306ee97342c02134"
}
# Only these two managed files differed in the signed 1.1.8 release.
V118={"shell.py":"5341be70ea222ccb3fbc0a6b98db52b08c29acc96edb41185cdeeaef0c8d018d",
      "xfdesktop-m6":"5009f74d1cbc8f661be7b17bec5f16fab6f35517266927205b25b42f6760d9aa"}
V119={"shell.py":"7de0e2a6fe5f2eabce4ecf6a89f59b93a238ca7e82a59e6a47db6483b1306799"}
V110={"shell.py":"d6a65e6684837734437014f4bb5e0b498efb2e09690a33f8d17c02f890935da2"}
V111={
    "shell.py": "055bad684d2966b4efc129515182a0fc82e5cd3463233436b2f026995ea35fb4",
    "rc.xml": "43a931099ad4d722db1a4ffc9e5e6b3affc49c2d056c1bf4e8002c35b3161779",
    "xfdesktop-m6": "b981cd29488746b3648de569876447812dedf52d63d3477ef3303c56292196ea"
}
V1281={
    "shell.py": "4635be109b2e1df742a95e927263048a6796a4ab9245e2202a6999959d241321",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "741837ccc854d9500541a062225ec4166cac1c7bc3d605add101c69a83f42a7b",
    "chooser.py": "d0d7fe0087c96279371dd9e8031d65ad44d03fcf103d627010f9b6681d87d969"
}
V1283={'shell.py': '875c25591d11e35427d4945c6701871ef621f3f498c9bc1959aebdf3224887a0'}
FIELD18={'shell.py': 'a1bb84a5110be0c52c413a830ef0d6f4d06486f609f8e147d8a6c6c0655fc4ea', 'engine.py': '47ea041844ee9169b50fef2c4ef9bc42943fd345dcc40d2c05d7ab41fb0598a3'}
V1282={'shell.py': 'cb9b835f44aa53afd2306c143ea01eaf06771eb667fc0c12cd3b7c591a7818ff', 'engine.py': '9abf7a96ed02ae383cfc67e6c0b8a66e51b3f3761209a3221def57bb9d80141d', 'chooser.py': 'd0d7fe0087c96279371dd9e8031d65ad44d03fcf103d627010f9b6681d87d969', 'xfdesktop-m6': '741837ccc854d9500541a062225ec4166cac1c7bc3d605add101c69a83f42a7b'}
FIELD19={'shell.py': '8d591a1e0962ee9b068664372097550cb71a20a2b2e7c4dd00e8e22d15a92034', 'vendor_workspace.py': '055fa1c78ee8c07b75cb8084a42edc30defc900b45f3a1426bbb883b70daf9d9'}
V1280={
    "shell.py": "96b44f17a3bed3f271add7a69feeaa781c57964df33b0fc06646b3eb3b9bfd74",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5",
    "chooser.py": "c247f268c057381d160ca27041d7ed5dc08c74a94e875b2a72da5c4525605220"
}
V1279={
    "shell.py": "eae43326c1ebd5b554873e11663bef149ae001beee34278f70337851a19130f7",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1278={
    "shell.py": "9a6fbe4a2a395a64ab2380ed926b98cd392e9b2decaadcf9addb8779420b80b6",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1277={
    "shell.py": "48da66f55c6280e2696449c372b4006b84aa0bd13bd745a36e7edb46238e403f",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1276={
    "shell.py": "133afcb7f536e624bb4c7d2bc5337a869b8762eabfb878d97e89c7de826ef129",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1275={
    "shell.py": "a0299c9d84a8e69fd5d67a23db56ce1f674b69be183bc0e5a9d984655b47f0aa",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1274={
    "shell.py": "1cd3ae2aed6d6d4c31b84ca82cbbe4bc8b69dfd89cc7c84e328f79e18be6c830",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1273={
    "shell.py": "ce12f72cbe9a659a5509218b1dd4febf5f69db5318452493f26fd6ec2cc4a375",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1272={
    "shell.py": "e4a60e25bd672f3d7e563dc283ea145dd026f266df6d395a9c19401e8a24c53e",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1269={
    "shell.py": "764581495038bbe9dc706c4e5f712e8669e4bec4b385bc422fd7cda614b9dd6e",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1268={
    "shell.py": "f5e1456383fdc7212c208b75fa239f4adcedf6cb64ba51af707c76c0869593f5",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1267={
    "shell.py": "04b9bdbf0175593dd7019538cd891985c5eebd08ca9a48b99658a99cb833db38",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1266={
    "shell.py": "bfe3451e715c25a12b79e690db962447d42f1158bdc20443c3cfcddd217d6eba",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1265={
    "shell.py": "923f227fb59c49e35582976f3ae81cda7171d7cbc637e6a371369cfbf8186378",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1264={
    "shell.py": "30d8956a1082f33e19e52ccb74e8214a2e05f6cd64f8baafadff26e98e5c73bb",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1263={
    "shell.py": "c816b80dc1acbe07fea0c320b0dcfdb4a2024464e2814e3c51347dbd83693e25",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1255={
    "shell.py": "93ac91e8b25e5ae60543349cc6f1ac0064aec5abfc21fbe9ec44e0e9a2aff05b",
    "labwc": "8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077",
    "release-core.sha256": "d491663856bcebf193ef7ed9dafb2f64b59c74dae881ccf2d5582bbaa0b09efd",
    "xfdesktop-m6": "8093cf71aac3abee3954861867b53b66395b353ea55b7c5cf9b174a39d5f88f5"
}
V1254={
    "shell.py": "eeeb41481d411928cde9452edd17a57d4cd93fbed0eff3042728b0961c210dda",
    "labwc": "6c5ba41930b50c1e95a8293dcdd4d7bbcf43c47aad095f491d3eb6273c19a007",
    "release-core.sha256": "1ea977c3847a793b02c133fac9c860836cc2a54954a59038b2eb05f58aaa0fc0",
    "xfdesktop-m6": "ba36297196ff6e1fdf72038f79e2e091c03ee8b7936299440334ad416eadda6b"
}
V1248={
    "shell.py": "eeeb41481d411928cde9452edd17a57d4cd93fbed0eff3042728b0961c210dda",
    "labwc": "6c5ba41930b50c1e95a8293dcdd4d7bbcf43c47aad095f491d3eb6273c19a007",
    "release-core.sha256": "1ea977c3847a793b02c133fac9c860836cc2a54954a59038b2eb05f58aaa0fc0",
    "xfdesktop-m6": "ba36297196ff6e1fdf72038f79e2e091c03ee8b7936299440334ad416eadda6b"
}
V1247={
    "shell.py": "eeeb41481d411928cde9452edd17a57d4cd93fbed0eff3042728b0961c210dda",
    "labwc": "6c5ba41930b50c1e95a8293dcdd4d7bbcf43c47aad095f491d3eb6273c19a007",
    "release-core.sha256": "1ea977c3847a793b02c133fac9c860836cc2a54954a59038b2eb05f58aaa0fc0",
    "xfdesktop-m6": "ba36297196ff6e1fdf72038f79e2e091c03ee8b7936299440334ad416eadda6b"
}
V1246={
    "shell.py": "eeeb41481d411928cde9452edd17a57d4cd93fbed0eff3042728b0961c210dda",
    "labwc": "6c5ba41930b50c1e95a8293dcdd4d7bbcf43c47aad095f491d3eb6273c19a007",
    "release-core.sha256": "1ea977c3847a793b02c133fac9c860836cc2a54954a59038b2eb05f58aaa0fc0",
    "xfdesktop-m6": "ba36297196ff6e1fdf72038f79e2e091c03ee8b7936299440334ad416eadda6b"
}
V1240={
    "shell.py": "5b75fa05a262a6e3070c47459c569bb01c66f86e5d4defc2e84ab99d05b677e0",
    "labwc": "a29a2e8f0b2113b7ee6d04c5a8b0e295217a456c2227314168dada568171816d",
    "release-core.sha256": "03a10cd2023bfcbf090637c5becb9dce8dbfa4e2d95f7ef13cff5edc506de50e"
}
V1239={
    "shell.py": "44fe9bc77701ec7e3a834de84c4f4ae1d29f6b43644f138b48a321636e0616b0",
    "labwc": "a29a2e8f0b2113b7ee6d04c5a8b0e295217a456c2227314168dada568171816d",
    "release-core.sha256": "03a10cd2023bfcbf090637c5becb9dce8dbfa4e2d95f7ef13cff5edc506de50e"
}
V1238={
    "shell.py": "43bd10d09cdb6087bf665f82e7b4e0673a463a63e7bbde3f1ae5ba090c13b489",
    "labwc": "a29a2e8f0b2113b7ee6d04c5a8b0e295217a456c2227314168dada568171816d",
    "release-core.sha256": "03a10cd2023bfcbf090637c5becb9dce8dbfa4e2d95f7ef13cff5edc506de50e"
}
V1237={
    "shell.py": "e3ffce8d5a8eec5463f518e1e1327fd6f9312c7bd587b878ed2f59aef7613dfd",
    "labwc": "a2be4290ef91214d1c4540b018cebbc122e7339e73411ec2033d5b98efcfc6f7",
    "release-core.sha256": "c959fbb4b80695e9aa259fc3abd2fd6ae659027b042561c8a8cdc8e2c8b072a3"
}
V1227={
    "shell.py": "240e1107c711a3ccc26df6a4385e74caf669b82fbfb7dce50cbfaf7d9fe0136b",
    "labwc": "32067bea826f4f500da2ea3e9a012609a6db3a6ddfac2155d46ebfbcf036ed0d",
    "release-core.sha256": "6e5a64c1139e8737273349af98bbaf2f6ce734a93e68f21d1206d94640fa2445"
}
V1226={
    "shell.py": "20690b1cf3bf5986278315b2a3396fd8ddfb869f2852175f43077bd0b9b7a275",
    "labwc": "129664e90b0522f24f16f2c9e78271139b5e1aa326768a87dd0b669ff3bafde8",
    "release-core.sha256": "dcd9a7af337c578f8f98dfe0b2e6225deccdbe7007f5420896bbc555c1051149"
}
V1225={
    "shell.py": "87f31627a036963b921165d7fdd8a99766bc44b4dabcd414621766e8484486bb"
}
V1220={
    "shell.py": "dee8402441b9268fcc7cfb6a881da079843e39716b3efaa3b9c74fac71ad684b"
}
V1219={
    "shell.py": "11ea599fad4f3e3dc0396d370d59ea8da63cf6e134c3d81cf6d6de5db8a75625"
}
V1218={
    "shell.py": "656fde518626496c99983751325fdcd16b1d0cf90fbe02948195d5627e6cd338"
}
V1217={
    "shell.py": "6539194d2a09b702d618eb3c8b48a839d243f6a333248df77930be11502ca73f",
    "start": "cb3cbb489c7691c6b933435d34dbe635eafe50501c74af202b0a832adab09d7f"
}
V116={
    "shell.py": "322e280eb4911788e4708474a8a120dcc032ebb975d4684b30bd0d45f8c76ebe",
    "xfdesktop-m6": "5eb298703fdff885549b36553f34188fd675fea30a81c6f25f33730c771306d9",
    "chooser.py": "9b78e4f091b65d2499f0eb449edf162caa3c5d9de2a20c991ee21cc8b7bea384",
    "rc.xml": "e340d71e0cb4f942b8dc61f4a1a2447324079445620b652b83dc77f52f109a62"
}
V115={'shell.py':'b97f70222b4ff56c2ae967639d48dfcdaf051a20de3b9071ecde6884a60fab21'}
V113={
    "labwc": "129664e90b0522f24f16f2c9e78271139b5e1aa326768a87dd0b669ff3bafde8",
    "rc.xml": "c21f2c617ab69202d5c08619269a2427992b1f86a16d3b28d77af3b378f525e2",
    "release-core.sha256": "dcd9a7af337c578f8f98dfe0b2e6225deccdbe7007f5420896bbc555c1051149",
    "shell.py": "fa8eef224b984785924e4a071b6d427b2068487e3e30a2a8fcf1dfc01de73871",
    "xfdesktop-m6": "5eb298703fdff885549b36553f34188fd675fea30a81c6f25f33730c771306d9"
}
V112={
    "labwc": "75e2115e5592a7a43d27cadf0e5197939cb51e6b1de793c4495c4cd3f0796d51",
    "rc.xml": "c21f2c617ab69202d5c08619269a2427992b1f86a16d3b28d77af3b378f525e2",
    "release-core.sha256": "8458ef671634ec2bd5008671906f810daa65f0715cfdf97a71477aa85d7667d5",
    "shell.py": "4bc39b1695071e24efdc367c1ff3811fc105b6bfb18b240a7ddb2ad6dd36bc5f",
    "xfdesktop-m6": "5eb298703fdff885549b36553f34188fd675fea30a81c6f25f33730c771306d9"
}
sha=lambda data:hashlib.sha256(data).hexdigest()

def check(condition,msg):
    if not condition:
        raise RuntimeError(msg)

def safe(p):
    check(p.parent.resolve()==p.parent and '..' not in p.parts,str(p))
    for d in p.parents:
        if d in (SERVICES,SERVICES.parent) and not os.path.lexists(d):continue
        st=d.stat()
        check(st.st_uid==0 and not st.st_mode&0o022,'unsafe parent '+str(d))

def verify_package():
    check(os.getuid()==0 and Path(__file__).resolve()==BASE/'admin.py','bad installation root')
    check(sha(MANAGER.read_bytes())=='6bf47a7fdb343eb95036b0769b4bf048c478dbb6044c053f31ddd4faa3dab388','unexpected graphics manager')
    check(sha((OLD/'manifest.json').read_bytes())=='6c600eec00ae4de0803454bb0a774189da0092c6a301b46aca8a23af1e04e86a','requires S800 desktop v1')
    manifest=json.loads((BASE/'manifest.json').read_bytes())
    for name,digest in manifest.items():
        p=BASE/name
        check(p.is_relative_to(BASE) and not p.is_symlink(),str(p))
        safe(p)
        check(not p.stat().st_uid and not p.stat().st_mode&0o022 and sha(p.read_bytes())==digest,name)
        if p.suffix=='.py' or p.name=='start':
            compile(p.read_bytes(),str(p),'exec')
    for tag in ('before','payload'):
        check(all(tag+'/'+p.name in manifest for p in (*MOTION,ENGINE,DISPLAY_TOOL)),'missing session files')
        check(os.access(BASE/tag/'labwc',os.X_OK),'compositor is not executable')
    before=(BASE/'before/release-core.sha256').read_bytes()
    line=lambda tag:(manifest[tag+'/labwc']+'  session/bin/labwc\n').encode()
    check(before.count(line('before'))==1 and
          before.replace(line('before'),line('payload'))==(BASE/'payload/release-core.sha256').read_bytes(),
          'unexpected graphics checksum change')
    check(manifest['update_apply.py'] in (BASE/'powerd.py').read_text(),'signed update worker digest')
    check({'device_support.py','device_view.py','decode.py','preview.py'}<=manifest.keys(),'missing desktop helper')
    for n in ('sheet','ffmpeg','ffprobe','pdftoppm','pdfinfo'):
        check('media/'+n in manifest and os.access(BASE/'media'/n,os.X_OK),'media helper '+n)
    check(manifest['payload/labwc'] in (BASE/'powerd.py').read_text(),'motion compositor digest')
    check({'pointers.py','pointer.atlas'}<=manifest.keys(),'native cursor files')
    check(sha(Path('/usr/bin/thunar').read_bytes())=='7d0775f7a865586e9dcc8819df1b4b22afcf7ac3aaf48c34af319be2229798a5','Thunar system package changed')
    check({'before/xfdesktop-m6','payload/xfdesktop-m6','look/bin/thunar','look/wallpapers/TsingWin-Violet-Lake.png'}<=manifest.keys(),'S800 look')
    check(all(str(p.relative_to(BASE)) in manifest for p in EXTRA.values()),'missing activation path')
    check(os.access(BASE/'look/bin/thunar',os.X_OK),'Thunar is not executable')
    for p in (*FILES,LINK,*EXTRA):
        safe(p)
    for sub in ('before','payload'):
        ElementTree.parse(BASE/sub/'rc.xml')
    check(manifest['payload/shell.py'] in (BASE/'powerd.py').read_text(),'power broker panel digest')
    subprocess.run(['desktop-file-validate',str(BASE/LINK.name)],check=True)
    subprocess.run(['/bin/sh','-n',str(BASE/'shortcut')],check=True)
    check(os.access(BASE/'shortcut',os.X_OK) and os.access('/usr/bin/dbus-send',os.X_OK),'shortcut command')
    check((BASE/'files.py').is_file() and os.access('/usr/bin/thunar',os.X_OK),'file manager')

def main(mode):
    verify_package()
    api=runpy.run_path(str(MANAGER))
    lock=(api['B']/'lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    db=json.loads(api['DB'].read_bytes())
    check(all(str(p) in db for p in TRACKED) and not any(str(p) in db for p in DIRECT),'tracking changed')
    snapshots={}
    for tag in ('before','payload'):
        snapshot=snapshots[tag]={}
        for p,perm in FILES.items():
            data=(BASE/tag/p.name).read_bytes()
            snapshot[p]=(api['regular'](data,perm),data)
        snapshot[LINK]=({'link':str((OLD if tag=='before' else BASE)/LINK.name)},None)
        for p,where in EXTRA.items():
            snapshot[p]=(None if tag=='before' else {'link':str(where)},None)
    if mode=='rehearse':
        import tempfile
        with tempfile.TemporaryDirectory(dir='/opt') as d:
            for tag in ('before','payload','before'):
                for p,t in snapshots[tag].items():
                    f=Path(d)/p.name
                    api['put'](f,*t)
                    check(api['state'](f)==t[0],str(f))
        print('Rehearsal OK, v1 to v1.1 and back on temporary files')
        return
    known=snapshots['before']
    target=snapshots['before' if mode in ('rollback','original') else 'payload']
    prev={}
    for p in known:
        now=api['state'](p)
        accepted=[s[p][0] for s in snapshots.values()]
        for previous in (V117,V118,V119,V110,V111,V112,V113,V115,V116,V1217,V1218,V1219,V1220,V1225,V1226,V1227,V1237,V1238,V1239,V1240,V1246,V1247,V1248,V1254,V1255,V1263,V1264,V1265,V1266,V1267,V1268,V1269,V1272,V1273,V1274,V1275,V1276,V1277,V1278,V1279,V1280,V1281,V1282,FIELD19,V1283,FIELD18):
            if p in FILES and p.name in previous:
                accepted.append(dict(mode=FILES[p],sha=previous[p.name]))
        if p==RC:
            accepted.append(dict(mode=0o644,sha='ccf5b5b1bcaa008b6bc6bed8a998fd31d5f4f2d90296327fd8cee02a27379618'))
            accepted.append(dict(mode=0o644,sha='f94ddb2ffba66cb046231b58f06e6ac89bcbb38a289d21e45229c850d0549706'))
        if p==SHELL:
            # On-board validation build. A panel-only refresh can leave the
            # running file manager, compositor and client applications intact.
            accepted.append(dict(mode=0o755,sha='0e7b6caf9414832904a89b40099972056411c6140483be2324e5b19a6d0c8a9b'))
            accepted.append(dict(mode=0o755,sha='a34e79ed925bc59c47862bca21b76604e6f4aa4a6bf64fc4cd7047bed9fb83c6'))
            accepted.append(dict(mode=0o755,sha='9f4ae28e6c15c4cdf80fd494820ba807435cf54335153dd17d6a68187d021b56'))
            accepted.append(dict(mode=0o755,sha='8c942453994dfd3667bfc2206bba631709910674f491f73baf96e0184a111388'))
            accepted.append(dict(mode=0o755,sha='76ef29eade91d506dd2551872cafaa177332c531476b54caf09612b5793cdeb8'))
            accepted.append(dict(mode=0o755,sha='7e0ca12d7b6e26bdba4afd53a5a2fadbedff918cc6567fc99a960e3ffb1d919b'))
            accepted.append(dict(mode=0o755,sha='d97de48fba10b55612931411dc0e5ca5909f5545dedb9c49e16fa057b95a17fc'))
            accepted.append(dict(mode=0o755,sha='bba1fad8b6bf229e0ac2be16e63beeb1df958881c01f1f0c135e5dfdf80b55f6'))
            accepted.append(dict(mode=0o755,sha='86aa934c28409440e3d213591fd695870cfc317754a7fb279b4aea03fc904d46'))
            accepted.append(dict(mode=0o755,sha='78ea8efbaefbf6ccd038dd1ff2a17e0d9440284326e7935d41f54f6f4dade531'))
            accepted.append(dict(mode=0o755,sha='4fbc67aab7468ba9c93ee155cf91624787bff6b39c951be6c00d7b7f36b2d3fd'))
            accepted.append(dict(mode=0o755,sha='b8d26f2bdd064da4834f7cbef726367697fc731957a4027373ce81fa93e3306c'))
        check(now in accepted,'unmanaged changes to '+str(p))
        if mode in ('verify','original'):
            check(now==target[p][0],'version mismatch '+str(p))
        prev[p]=(now,p.read_bytes() if p in FILES else None)
    row=db[str(SHELL)]
    if (mode in ('plan','apply') and prev[SHELL][0] in (dict(mode=0o755,sha=x['shell.py']) for x in (FIELD18,FIELD19))
            and row['new']==dict(mode=0o755,sha=V1282['shell.py']) and 'intermediate' not in row):
        row['intermediate']=prev[SHELL][0]
    for p in TRACKED:
        check(prev[p][0] in (db[str(p)]['new'],db[str(p)].get('intermediate')),'graphics tracking mismatch '+str(p))
    if mode in ('verify','original'):
        print('Desktop files and guide OK',mode)
        return
    api['install'](db,{p:target[p] for p in TRACKED},True)
    if mode=='plan':
        print('Would update:',*[str(p) for p in target if prev[p][0]!=target[p][0]])
        return
    if mode not in ('apply','rollback'):
        raise ValueError(mode)
    if prev==target:
        print('Desktop files already current')
        return
    try:
        for p in DIRECT:
            if prev[p][0]!=target[p][0]:
                check(api['state'](p)==prev[p][0],'intervening change '+str(p))
                api['put'](p,*target[p])
        api['install'](db,{p:target[p] for p in TRACKED},False)
        for p,t in target.items():
            check(api['state'](p)==t[0],'verification failed '+str(p))
    except BaseException:
        for p in DIRECT:
            if api['state'](p)==target[p][0] and prev[p][0]!=target[p][0]:
                api['put'](p,*prev[p])
        api['install'](json.loads(api['DB'].read_bytes()),{p:prev[p] for p in TRACKED},False)
        raise
    print('Desktop files',mode,'OK')

if __name__=='__main__':
    main(sys.argv[1])

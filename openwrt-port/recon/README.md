# recon/ — uBootKit 仓库分支侦察数据（中文）

`tree-*.json.gz` 为 `sdzbzyh/uboot-qsdk12.5-build` 九个分支的完整 git tree 递归清单
（api.github.com `git/trees/<branch>?recursive=1` 原始返回，gzip 压缩存档），
供离线复查各分支文件构成使用。原始 JSON 解压后即为树对象数组。

分支清单：main、fix/fg2000-aw9523-led、feature/pa220-independent-build、
feature/pa220-octeon、feature/pa220-maintenance、feature/pa220-ubootkit-web、
arena/8dd2788f-uboot-qsdk12-5-build、arena/c9552be4-uboot-qsdk12-5-build、
arena/fceca22a-uboot-qsdk12-5-build。

结论性内容已整理入 `openwrt-port/vendor/PROVENANCE.md` 与
`openwrt-port/docs/uBootKit-移植方案.md`。

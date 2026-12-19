# LuCI 模板真机制复现器（2026-12-19）

真 ucode + 真 runtime.uc（proto 链/include 机制）+设备真值桩（boardinfo=null、
mediaurlbase=/luci-static/bootstrap、uhttpd.listen_https 等）渲染六模板链。

复现/回归步骤（宿主 x86）：
1. 构建 ucode（jow-/ucode，-DUCI_SUPPORT=OFF 等只留 json-c）与 json-c；
2. `sudo mkdir -p /usr/share/ucode/luci && sudo cp -r <slice解包>/usr/share/ucode/luci/template /usr/share/ucode/luci/`
3. `ucode -L <stub目录含 uci.uc/luci/core.uc/luci/runtime.uc> -L <ucode build dir> luci_repro.uc`
4. 判读：T1–T8 全部 RENDER OK 才可交付；任一 THROW 即模板链仍有 null 点。

历史判读：未补 themes/bootstrap/header.ut:21（boardinfo.hostname）复现设备同错
"left-hand side expression is null"；overlay 三件（template/sysauth.ut +
themes/bootstrap/header.ut + themes/bootstrap/footer.ut）下 T1–T8 全绿。

2026-12-19 三弹增补：T9–T12 = **ubus=null 场景**（实机 connect() 失败=env.ubus=null，
模板 `ubus.call` = null.call = "left-hand side expression is null"）。历轮桩里
ubus 恒为对象=真凶掩蔽之根；负对照（去掉 ubus?.）必崩 header.ut:11。
判读口径：T1–T12 全 RENDER OK 才可交付；报错含 --render-stack file:line 为
runtime 自报钉输出（残余 null 点自己报位置）。

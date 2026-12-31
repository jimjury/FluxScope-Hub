package com.fluxscope.android.core

data class PairingInput private constructor(val name: String, val invitation: String) {
    companion object {
        fun parse(name: String, invitation: String): PairingInput {
            val label=name.trim();val code=invitation.trim()
            require(label.length in 1..80 && label.none { it.code < 32 }) { "客户端名称应为1至80字，不含控制字符" }
            require(Regex("[A-Za-z0-9_-]{32}").matches(code)) { "请输入管理员签发的32位一次性邀请码" }
            return PairingInput(label,code)
        }
    }
}

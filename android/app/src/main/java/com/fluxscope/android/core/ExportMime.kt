package com.fluxscope.android.core

fun exportMime(value: String?): String = value?.substringBefore(';')?.trim()?.lowercase(java.util.Locale.ROOT)
    ?.takeIf { Regex("[a-z0-9.+-]+/[a-z0-9.+-]+").matches(it) } ?: "application/octet-stream"

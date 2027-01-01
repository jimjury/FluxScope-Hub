package com.fluxscope.android.workspace

/** HTML accepts extensions too; DocumentsUI requires individual MIME filters. */
object FileAcceptTypes {
    fun normalize(raw: Array<String>, extensionMime: (String) -> String?): Array<String> {
        val result=linkedSetOf<String>()
        for(type in raw.flatMap { it.split(',') }.map { it.trim().lowercase() }.filter { it.isNotEmpty() }) {
            val mime=if(type.startsWith('.')) extensionMime(type.drop(1)) else type
            if(mime==null || !mime.matches(Regex("[a-z0-9!#$&^_.+*-]+/[a-z0-9!#$&^_.+*-]+"))) return arrayOf("*/*")
            result.add(mime)
            if(type==".csv" || mime in setOf("text/csv","text/comma-separated-values","application/csv")) {
                result.add("text/csv");result.add("text/comma-separated-values");result.add("application/csv")
            }
        }
        return if(result.isEmpty() || "*/*" in result) arrayOf("*/*") else result.toTypedArray()
    }
}

package com.fluxscope.android

import androidx.test.platform.app.InstrumentationRegistry
import android.graphics.Bitmap
import java.io.File

/** Use AGP's collected test-output directory, which survives tested-APK cleanup. */
object TestEvidence {
    fun screenshot(name: String) {
        val i=InstrumentationRegistry.getInstrumentation()
        val configured=InstrumentationRegistry.getArguments().getString("additionalTestOutputDir")
        val root=if(configured.isNullOrBlank()) File(i.targetContext.getExternalFilesDir(null),"test-evidence") else File(configured,"screenshots")
        check(root.mkdirs() || root.isDirectory)
        val bitmap=checkNotNull(i.uiAutomation.takeScreenshot())
        File(root,"$name.png").outputStream().use{check(bitmap.compress(Bitmap.CompressFormat.PNG,100,it))};bitmap.recycle()
    }
}

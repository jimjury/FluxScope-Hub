package com.fluxscope.android

import androidx.annotation.Keep
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.runner.Description
import org.junit.runner.Result
import org.junit.runner.notification.Failure
import org.junit.runner.notification.RunListener
import java.io.File

/** XML for testing the exact locally signed release APK; never part of the app. */
@Keep
class ReleaseEvidenceListener:RunListener() {
    private data class Case(val description:Description,var failure:String?=null,var skipped:Boolean=false,var finished:Boolean=false)
    private val cases=linkedMapOf<String,Case>()
    override fun testStarted(description:Description) { cases[description.displayName]=Case(description) }
    override fun testFailure(failure:Failure) { cases.getOrPut(failure.description.displayName){Case(failure.description)}.failure=failure.trace.take(6000) }
    override fun testAssumptionFailure(failure:Failure) { cases.getOrPut(failure.description.displayName){Case(failure.description)}.skipped=true }
    override fun testIgnored(description:Description) { cases[description.displayName]=Case(description,skipped=true,finished=true) }
    override fun testFinished(description:Description) { cases[description.displayName]?.finished=true }
    override fun testRunFinished(result:Result) {
        val output=InstrumentationRegistry.getArguments().getString("additionalTestOutputDir") ?: error("Release evidence path missing")
        val root=File(output);check(root.mkdirs() || root.isDirectory)
        File(root,"release-results.xml").outputStream().use { stream ->
            val xml=android.util.Xml.newSerializer();xml.setOutput(stream,"UTF-8");xml.startDocument("UTF-8",true)
            xml.startTag(null,"testsuite");xml.attribute(null,"name","FluxScope signed release")
            val target=InstrumentationRegistry.getInstrumentation().targetContext
            xml.attribute(null,"application_id",target.packageName);xml.attribute(null,"source_commit",BuildConfig.BUILD_COMMIT)
            xml.attribute(null,"version",BuildConfig.VERSION_NAME);xml.attribute(null,"debuggable",((target.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE)!=0).toString())
            xml.attribute(null,"tests",cases.size.toString());xml.attribute(null,"failures",cases.values.count{it.failure!=null || !it.finished}.toString());xml.attribute(null,"errors","0");xml.attribute(null,"skipped",cases.values.count{it.skipped}.toString())
            for(c in cases.values) {
                xml.startTag(null,"testcase");xml.attribute(null,"classname",c.description.className.orEmpty());xml.attribute(null,"name",c.description.methodName.orEmpty())
                if(c.failure!=null || !c.finished){xml.startTag(null,"failure");xml.text(c.failure ?: "Test did not finish");xml.endTag(null,"failure")}
                if(c.skipped){xml.startTag(null,"skipped");xml.endTag(null,"skipped")}
                xml.endTag(null,"testcase")
            }
            xml.endTag(null,"testsuite");xml.endDocument()
        }
    }
}

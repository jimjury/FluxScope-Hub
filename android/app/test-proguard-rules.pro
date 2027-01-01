# This is a compile-time Error Prone annotation in instrumented-test dependencies.
# Android has no Java compiler model; it is never loaded by the application.
-dontwarn javax.lang.model.element.Modifier
-keep class com.fluxscope.android.ReleaseEvidenceListener { *; }

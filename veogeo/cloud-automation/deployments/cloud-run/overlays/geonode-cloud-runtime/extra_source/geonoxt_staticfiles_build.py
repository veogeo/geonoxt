"""Static file storage used only while collecting the Cloud Run image."""

from whitenoise.storage import CompressedManifestStaticFilesStorage


class BuildManifestStaticFilesStorage(CompressedManifestStaticFilesStorage):
    """Generate WhiteNoise's runtime manifest without rewriting CSS URLs.

    The packaged MapStore theme references an optional react-widgets GIF that
    is not present in its wheel. Django's default CSS post-processor aborts the
    image build on that reference. Keeping CSS URLs intact lets collectstatic
    create the hashed files and standard WhiteNoise manifest; the runtime still
    serves them with CompressedManifestStaticFilesStorage.
    """

    patterns = ()

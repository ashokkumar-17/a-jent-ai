import unittest

from dashboard.app import (
    ALLOWED_RESUME_EXTS,
    MAX_RESUME_UPLOAD_BYTES,
    _validate_resume_upload,
    app,
)


class TestResumeUploadValidation(unittest.TestCase):
    def test_only_parser_supported_extensions_are_allowed(self):
        self.assertEqual(ALLOWED_RESUME_EXTS, {".pdf", ".docx"})
        self.assertIsNone(_validate_resume_upload("resume.pdf", b"%PDF-1.7"))
        self.assertIsNone(_validate_resume_upload("resume.docx", b"PK\x03\x04"))

    def test_legacy_doc_extension_is_rejected(self):
        self.assertIn("PDF or DOCX", _validate_resume_upload("resume.doc", b""))

    def test_extension_does_not_override_invalid_pdf_signature(self):
        self.assertIn("PDF signature", _validate_resume_upload("resume.pdf", b"not a pdf"))

    def test_extension_does_not_override_invalid_docx_signature(self):
        self.assertIn("DOCX signature", _validate_resume_upload("resume.docx", b"not a zip"))

    def test_upload_request_size_is_limited_to_ten_megabytes_by_default(self):
        self.assertEqual(MAX_RESUME_UPLOAD_BYTES, 10 * 1024 * 1024)
        self.assertEqual(app.config["MAX_CONTENT_LENGTH"], MAX_RESUME_UPLOAD_BYTES)


if __name__ == "__main__":
    unittest.main()

class AllowlistTests(unittest.TestCase):
    def test_unknown_managed_field_is_rejected_with_its_name(self):
        with self.assertRaises(isync.SyncError) as ctx:
            isync.validate_managed({"title": "x", "human_note": "keep"},
                                   isync.LINEAR_MANAGED_FIELDS, entity="phase 74")
        self.assertIn("human_note", str(ctx.exception))
        self.assertIn("phase 74", str(ctx.exception))
        with self.assertRaises(isync.SyncError):
            isync.validate_managed({"title": "x", "comments": "keep"},
                                   isync.NOTION_MANAGED_FIELDS)
        isync.validate_managed({"title": "x"}, isync.LINEAR_MANAGED_FIELDS)


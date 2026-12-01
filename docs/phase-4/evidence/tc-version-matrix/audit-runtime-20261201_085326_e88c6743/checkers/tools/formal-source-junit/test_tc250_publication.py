"""The Java oracle comparison must retain every decimal digit."""
import unittest
from verify_tc250_publication import semantic_json


class ExactUndoSemantics(unittest.TestCase):
    def test_sub_float_precision_change_is_detected(self):
        self.assertNotEqual(semantic_json(b'{"value":9007199254740993.1250}'),semantic_json(b'{"value":9007199254740993.1251}'))

    def test_original_java_list_and_class_annotations_are_normalized(self):
        self.assertEqual(semantic_json(b'{"@class":"original","rows":["java.util.ArrayList",[{"@class":"row","id":9007199254740993}]]}'),semantic_json(b'{"rows":[{"id":9007199254740993}]}'))

    def test_byte_array_and_sql_type_are_not_discarded(self):
        self.assertNotEqual(semantic_json(b'{"value":["[B","AQ=="],"type":-3}'),semantic_json(b'{"value":["[B","Ag=="],"type":-3}'))
        self.assertNotEqual(semantic_json(b'{"type":3}'),semantic_json(b'{"type":4}'))


if __name__=='__main__':unittest.main()

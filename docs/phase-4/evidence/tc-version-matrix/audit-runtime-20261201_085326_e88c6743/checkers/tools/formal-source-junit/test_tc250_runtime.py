"""Original 2.5 launcher must not inherit the 2.8 launcher or overlay paths."""
import unittest
import tc250_runtime as runtime


class LaunchArguments(unittest.TestCase):
    def test_original_launcher_and_complete_original_library_path(self):
        args=runtime.java_arguments()
        self.assertIn('org.springframework.boot.loader.PropertiesLauncher',args)
        self.assertIn('-Dloader.path=/original-server/lib,/mysql-driver.jar',args)
        self.assertEqual(args[args.index('-cp')+1],'/original-server/target/seata-server.jar')
        self.assertNotIn('org.springframework.boot.loader.launch.PropertiesLauncher',args)
        self.assertFalse(any('overlay' in value or 'retry-guard' in value for value in args))

    def test_source_schema_is_extracted_from_pinned_distribution(self):
        runtime.validate_schema_path('script/server/db/mysql.sql')
        runtime.validate_schema_path('script/client/at/db/mysql.sql')
        for path in ['../mysql.sql','script/server/db/postgresql.sql','/tmp/mysql.sql']:
            with self.assertRaises(ValueError):runtime.validate_schema_path(path)


if __name__=='__main__':unittest.main()

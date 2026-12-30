import unittest
from unittest.mock import patch, MagicMock
import os
import json
from pipeline import (
    deduplicate_reports,
    load_existing_data,
    process_tiuli_files,
    process_wildflowers_website,
    save_data,
    scrape_wildflowers_page,
)

class TestPipeline(unittest.TestCase):

    def setUp(self):
        # Create a mock session object
        self.mock_session = MagicMock()

        # Create a mock geocache
        self.mock_geocache = {}

        # Create a temporary directory for test files
        self.test_dir = 'test_data'
        os.makedirs(self.test_dir, exist_ok=True)

        # Create a dummy HTML file for testing
        self.html_file_path = os.path.join(self.test_dir, 'test.html')
        with open(self.html_file_path, 'w', encoding='utf-8') as f:
            f.write("""
            <article class="shadow-card">
                <div class="user-details">
                    <span class="text-grey-900">Test Observer</span>
                    <span class="text-grey-700">01/01/2024</span>
                </div>
                <div class="report-details">
                    <div class="mt-1">Test report content.</div>
                    <h2 class="m-0 font-bold text-lg lg:text-2xl"><a>Test Flower</a></h2>
                    <span>מיקום: Test Location</span>
                </div>
            </article>
            """)

    def tearDown(self):
        # Clean up the test files and directory
        os.remove(self.html_file_path)
        os.rmdir(self.test_dir)

    @patch('pipeline.get_coordinates')
    def test_process_tiuli_files(self, mock_get_coordinates):
        # Mock the get_coordinates function to return empty coordinates
        mock_get_coordinates.return_value = []

        # Run the process_tiuli_files function
        new_reports = process_tiuli_files([], self.mock_geocache, self.mock_session, html_dir=self.test_dir)

        # Check that the function returns the expected number of reports
        self.assertEqual(len(new_reports), 1)

        # Check that the report has the expected data
        report = new_reports[0]
        self.assertEqual(report['title'], 'Test Flower')
        self.assertEqual(report['description'], ['Test report content.'])
        self.assertEqual(report['locations'], ['Test Location'])
        self.assertEqual(report['flowers'], ['Test Flower'])
        self.assertEqual(report['observer'], 'Test Observer')
        self.assertEqual(report['date'], '01/01/2024')

    @patch('pipeline.get_coordinates')
    def test_process_tiuli_files_duplicate_filtering(self, mock_get_coordinates):
        mock_get_coordinates.return_value = []

        # Mock existing_data that should match our dummy HTML file
        existing_data = [{
            'source_file': os.path.join(self.test_dir, 'test.html'),
            'observer': 'Test Observer',
            'date': '01/01/2024',
            'title': 'Test Flower',
            'description': ['Test report content.']
        }]

        # Run the process_tiuli_files function with existing_data
        new_reports = process_tiuli_files(existing_data, self.mock_geocache, self.mock_session, html_dir=self.test_dir)

        # Since it is a duplicate, it should be filtered out
        self.assertEqual(len(new_reports), 0)

    def test_save_data(self):
        # Create some test data
        test_data = [
            {'title': 'Test Flower', 'date': '01/01/2024', 'description': ['Test report content.']},
            {'title': 'Test Flower', 'date': '01/01/2024', 'description': ['Test report content.']},
        ]

        # Save the data to a temporary file
        test_file_path = os.path.join(self.test_dir, 'test_data.json')
        save_data(test_data, filepath=test_file_path)

        # Check that the file was created
        self.assertTrue(os.path.exists(test_file_path))

        # Check that the file contains the expected data
        with open(test_file_path, 'r', encoding='utf-8') as f:
            saved_data = json.load(f)
        self.assertEqual(len(saved_data), 1)

        # Clean up the test file
        os.remove(test_file_path)

    def test_load_existing_data_rejects_corrupt_file(self):
        test_file_path = os.path.join(self.test_dir, 'broken.json')
        with open(test_file_path, 'w', encoding='utf-8') as f:
            f.write('{')

        with self.assertRaises(ValueError):
            load_existing_data(test_file_path)

        os.remove(test_file_path)

    @patch('pipeline.init_requests_session')
    def test_scrape_wildflowers_page(self, mock_init_session):
        # Mock the session's get method to return a dummy HTML response
        mock_response = MagicMock()
        mock_response.text = """
        <div class="aboutBody">
            <b>Test Title</b><br>
            תאריך: 01/01/2024<br>
            Some description text.
            <a href="mailto:test@example.com">Test Reporter</a>
        </div>
        """
        mock_response.raise_for_status = MagicMock()
        self.mock_session.get.return_value = mock_response
        mock_init_session.return_value = self.mock_session

        # Run the scrape_wildflowers_page function
        reports = scrape_wildflowers_page(1, self.mock_session)

        # Check that the function returns the expected number of reports
        self.assertEqual(len(reports), 1)

        # Check that the report has the expected data
        report = reports[0]
        self.assertEqual(report['title'], 'Test Title')
        self.assertEqual(report['date'], '01/01/2024')
        self.assertEqual(report['reporter'], 'Test Reporter')
        self.assertEqual(report['description'], ['Some description text.'])

    def test_scrape_wildflowers_page_keeps_report_fields_separate(self):
        response = MagicMock()
        response.text = """
        <div class="aboutBody">
            <b>First Flower</b><br>
            תאריך: 01/01/2024<br>
            First report description.
            <a href="mailto:first@example.com">First Reporter</a><br>
            <b>Second Flower</b><br>
            תאריך: 02/01/2024<br>
            Second report description.
            <a href="mailto:second@example.com">Second Reporter</a>
        </div>
        """
        self.mock_session.get.return_value = response

        reports = scrape_wildflowers_page(1, self.mock_session)

        self.assertEqual(len(reports), 2)
        self.assertEqual(reports[0]['description'], ['First report description.'])
        self.assertEqual(reports[0]['reporter'], 'First Reporter')
        self.assertEqual(reports[1]['description'], ['Second report description.'])
        self.assertEqual(reports[1]['reporter'], 'Second Reporter')

    @patch('pipeline.time.sleep')
    @patch('pipeline.scrape_wildflowers_page')
    def test_process_wildflowers_retries_failed_page(self, mock_scrape, _mock_sleep):
        mock_scrape.side_effect = [
            None,
            [{'title': 'Flower', 'date': '01/01/2024', 'description': ['Near Haifa']}],
            [],
        ]
        with patch('pipeline.extract_flower_and_location', return_value=([], [])):
            with patch('pipeline.get_coordinates', return_value=[]):
                reports = process_wildflowers_website(
                    [], self.mock_geocache, MagicMock(), self.mock_session
                )

        self.assertEqual(len(reports), 1)
        self.assertEqual(mock_scrape.call_count, 3)

    def test_deduplicate_reports_keeps_distinct_observations(self):
        reports = [
            {'title': 'Flower', 'date': '01/01/2024', 'reporter': 'First', 'description': ['One']},
            {'title': ' Flower ', 'date': '01/01/2024', 'reporter': 'First', 'description': ['One']},
            {'title': 'Flower', 'date': '01/01/2024', 'reporter': 'Second', 'description': ['Two']},
        ]

        self.assertEqual(len(deduplicate_reports(reports)), 2)

if __name__ == '__main__':
    unittest.main()

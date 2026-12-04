"""Pruebas rápidas del extractor de tiempos (sin abrir videos)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "extract_data.py"
SPEC = importlib.util.spec_from_file_location("extract_data", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
extract_data = importlib.util.module_from_spec(SPEC)
sys.modules["extract_data"] = extract_data
SPEC.loader.exec_module(extract_data)


class HelpersTest(unittest.TestCase):
    def test_natural_key(self) -> None:
        names = ["10.jpg", "2.jpg", "01.jpg", "1.jpg"]
        self.assertEqual(
            sorted(names, key=extract_data.natural_key),
            ["01.jpg", "1.jpg", "2.jpg", "10.jpg"],
        )

    def test_parse_number_list(self) -> None:
        self.assertEqual(
            extract_data.parse_number_list("1, 3, 10-12"),
            {1, 3, 10, 11, 12},
        )
        self.assertIsNone(extract_data.parse_number_list(None))

    def test_audio_offset_is_subtracted(self) -> None:
        segments = [
            extract_data.Segment("01.jpg", 0, 0, 1.0),
            extract_data.Segment("02.jpg", 10_000, 10_000, 1.0),
        ]
        adjusted = extract_data.apply_audio_offset(segments, 549)
        self.assertEqual(adjusted[0].start_ms, 0)
        self.assertEqual(adjusted[1].start_ms, 9_451)

    def test_initial_fade(self) -> None:
        import numpy as np

        diffs = np.zeros(100, dtype=np.float32)
        diffs[2:20] = 1.0
        self.assertEqual(
            extract_data.initial_fade_end(diffs, fps=30, threshold=0.1), 20
        )
        self.assertEqual(
            extract_data.initial_fade_end(np.zeros(100, dtype=np.float32), 30, 0.1),
            0,
        )


class BuildXmlTest(unittest.TestCase):
    def test_updates_only_cached_hymn(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "data.xml"
            source.write_text(
                '<?xml version="1.0"?><himnos>'
                '<h n="1" t="Uno"><lyrics folder="viejo"><lyric name="x" start="1" /></lyrics></h>'
                '<h n="2" t="Dos"><lyrics folder="viejo"><lyric name="y" start="2" /></lyrics></h>'
                "</himnos>",
                encoding="utf-8",
            )
            cache = root / "timings"
            cache.mkdir()
            (cache / "001.json").write_text(
                json.dumps(
                    {
                        "number": 1,
                        "folder": "nuevo",
                        "segments": [
                            {"name": "01.jpg", "start_ms": 0},
                            {"name": "02.jpg", "start_ms": 1234},
                        ],
                        "version": extract_data.CACHE_VERSION,
                    }
                ),
                encoding="utf-8",
            )

            output = root / "data-ext.xml"
            updated = extract_data.build_xml(source, output, cache)
            self.assertEqual(updated, 1)

            xml_root = ET.parse(output).getroot()
            first = xml_root.find("h")
            second = xml_root.findall("h")[1]
            assert first is not None and second is not None
            lyrics = first.find("lyrics")
            assert lyrics is not None
            self.assertEqual(lyrics.attrib["folder"], "nuevo")
            self.assertEqual(
                [(item.attrib["name"], item.attrib["start"]) for item in lyrics],
                [("01.jpg", "0"), ("02.jpg", "1234")],
            )
            # El himno sin caché conserva sus datos originales.
            self.assertEqual(second.find("lyrics").attrib["folder"], "viejo")

    def test_manual_override_wins(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "data.xml"
            source.write_text(
                '<?xml version="1.0"?><himnos><h n="1" t="Uno" /></himnos>',
                encoding="utf-8",
            )
            cache = root / "timings"
            (cache / "manual").mkdir(parents=True)
            (cache / "001.json").write_text(
                json.dumps(
                    {
                        "number": 1,
                        "folder": "auto",
                        "segments": [{"name": "01.jpg", "start_ms": 1000}],
                        "version": extract_data.CACHE_VERSION,
                    }
                ),
                encoding="utf-8",
            )
            (cache / "manual" / "001.json").write_text(
                json.dumps(
                    {
                        "number": 1,
                        "folder": "manual",
                        "segments": [{"name": "01.jpg", "start_ms": 2000}],
                    }
                ),
                encoding="utf-8",
            )

            output = root / "data-ext.xml"
            extract_data.build_xml(source, output, cache)

            lyrics = ET.parse(output).getroot().find("h/lyrics")
            assert lyrics is not None
            self.assertEqual(lyrics.attrib["folder"], "manual")
            self.assertEqual(lyrics[0].attrib["start"], "2000")


if __name__ == "__main__":
    unittest.main()

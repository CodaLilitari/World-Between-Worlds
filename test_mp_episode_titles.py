"""Asset-free regression checks for reviewed multiplayer level-title UNI conversion."""
import hashlib
import unittest

import bridge


def source_rule(data, declared, entries):
    return {
        'sha256': hashlib.sha256(data).hexdigest(),
        'declared_count': declared,
        'entry_count': entries,
    }


class MultiplayerEpisodeTitleTests(unittest.TestCase):
    def convert(self, data, rule):
        return bridge.community_title_strings(data, 'MAP', 'BR_MP42', rule)

    def test_rekeys_title_and_briefing_without_touching_values_or_unrelated_keys(self):
        # The source header undercounts the final entry, as in Felicity.
        source = (b'MSGS 5\r\n\r\n# "MAP_TEXT_00" 0 "ignored"\r\n'
                  b'"MAP" 0 "MAP_TEXT_00"\r\n'
                  b'"MAP_TEXT_00" 0 "MAP"\r\n'
                  b'"MAP_TEXT_01" 0 "An auteur\x92s studio"\r\n'
                  b'"MAP_TEXTURE" 0 "MAP"\r\n'
                  b'"OTHER_TEXT_00" 0 "Unrelated contributor"\r\n'
                  b'"MAP_TEXT_02" 0 "studio.example"\r\nEND\r\n')
        expected = (b'MSGS 6\n\n# "MAP_TEXT_00" 0 "ignored"\n'
                    b'"BR_MP42" 0 "MAP_TEXT_00"\n'
                    b'"BR_MP42_TEXT_00" 0 "MAP"\n'
                    b'"BR_MP42_TEXT_01" 0 "An auteur\x92s studio"\n'
                    b'"MAP_TEXTURE" 0 "MAP"\n'
                    b'"OTHER_TEXT_00" 0 "Unrelated contributor"\n'
                    b'"BR_MP42_TEXT_02" 0 "studio.example"\nEND\n')
        self.assertEqual(self.convert(source, source_rule(source, 5, 6)), expected)

    def test_correctly_declared_table_keeps_its_count(self):
        source = b'MSGS 1\n"MAP" 0 "Map title"\nEND\n'
        self.assertEqual(self.convert(source, source_rule(source, 1, 1)),
                         b'MSGS 1\n"BR_MP42" 0 "Map title"\nEND\n')

    def test_native_reader_receives_a_terminated_end_row(self):
        source = b'MSGS 1\n"MAP" 0 "Title"\n"MAP_TEXT_00" 0 "By author"\nEND'
        output = self.convert(source, source_rule(source, 1, 2))
        self.assertEqual(output, b'MSGS 2\n"BR_MP42" 0 "Title"\n"BR_MP42_TEXT_00" 0 "By author"\nEND\n')

    def test_source_hash_must_match_the_original_bytes(self):
        source = b'MSGS 1\r\n"MAP" 0 "Map title"\r\nEND\r\n'
        with self.assertRaises(ValueError):
            self.convert(source.replace(b'\r\n', b'\n'), source_rule(source, 1, 1))

    def test_header_and_entry_count_are_independently_pinned(self):
        source = b'MSGS 1\n"MAP" 0 "Map title"\n"MAP_TEXT_00" 0 "Credit"\nEND\n'
        for declared, entries in ((2, 2), (1, 1)):
            with self.subTest(declared=declared, entries=entries), self.assertRaises(ValueError):
                self.convert(source, source_rule(source, declared, entries))

    def test_duplicate_source_keys_and_destination_collisions_are_rejected(self):
        for other_key in (b'MAP', b'BR_MP42', b'BR_MP42_TEXT_00'):
            source = (b'MSGS 3\n"MAP" 0 "Title"\n"MAP_TEXT_00" 0 "Author"\n"'
                      + other_key + b'" 0 "Competing value"\nEND\n')
            with self.subTest(other_key=other_key), self.assertRaises(ValueError):
                self.convert(source, source_rule(source, 3, 3))


if __name__ == '__main__':
    unittest.main()

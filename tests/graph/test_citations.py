from niyam.graph.citations import Resolver, address, mentions
from niyam.types import Passage


def passage(pid, doc, key, text=""):
    return Passage(pid=pid, document_id=doc, passage_id=key, text=text)


def test_lists_and_ranges():
    text = "Rules 19.17.1, 19.17.2 and 19.18.1. Rules 3.2.1 to 3.2.5."
    assert [m.number for m in mentions(text)] == [
        "19.17.1",
        "19.17.2",
        "19.18.1",
        "3.2.1",
        "3.2.2",
        "3.2.3",
        "3.2.4",
        "3.2.5",
    ]
    assert list(mentions(text))[-2].citation == "Rules 3.2.1 to 3.2.5"


def test_scope_and_duplicates():
    source = passage("s", 3, "19.19.1.(1)", "See paragraph (2) and Rule 3.5.7(c).")
    resolver = Resolver(
        [
            source,
            passage("a", 3, "19.19.1.(2)"),
            passage("b", 3, "3.5.7"),
            passage("c", 3, "3.5.7"),
            passage("d", 7, "3.5.7"),
            passage("e", 3, "3.5.7.Guidance"),
        ]
    )
    edges, total, resolved = resolver.resolve(source)
    assert total == resolved == 2
    assert [e.to_pid for e in edges] == ["a", "b", "c"]
    assert all(e.citation in e.evidence and e.resolver == "rule" for e in edges)


def test_scoped_alias_and_section():
    source = passage("s", 7, "1", "Section 102(2) of FSMR, COBS Rule 3.2.1 and the AML Rulebook")
    resolver = Resolver(
        [
            source,
            passage("a", 17, "Part 9.102.(2)"),
            passage("extra", 17, "Schedule 1.102.(2)"),
            passage("b", 3, "3.2.1"),
            passage("c", 1, "1."),
            passage("wrong", 7, "3.2.1"),
        ]
    )
    edges, _, _ = resolver.resolve(source)
    assert [e.to_pid for e in edges] == ["a", "b", "c"]


def test_headings_and_guidance():
    assert address("APP4.A4.3.7") == "a4.3.7"
    assert address("PART 2.3.3.3.(1)") == "3.3.3(1)"
    assert address("3.9.1.Guidance") == "3.9.1.guidance"
    assert address("57)") == "57"
    assert address("2.") == "2"
    p = passage("s", 17, "Part 9.102.(1)", "Chapter 4, Part 9, Article 5, Section 19.5.")
    resolver = Resolver(
        [passage(key, 17, key) for key in ["Part 9.Chapter 4", "Part 9", "5", "19.5"]]
    )
    assert resolver.resolve(p)[2] == 4


def test_missing_subclause_does_not_cite_its_siblings():
    source = passage("s", 17, "Part 6.68.(4)", "See subsection (a) and subsection (9).")
    resolver = Resolver([source, passage("wrong", 17, "Part 6.68.(5)")])
    assert resolver.resolve(source)[0] == []


def test_named_book_with_a_rule_uses_the_rule():
    source = passage("s", 7, "2.1", "See the AML Rulebook Rule 1.1.1.")
    resolver = Resolver([source, passage("title", 1, "1."), passage("rule", 1, "1.1.1")])
    assert [e.to_pid for e in resolver.resolve(source)[0]] == ["rule"]

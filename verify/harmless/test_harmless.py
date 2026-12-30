import cable_rules
import crowd_rules
import lesson_rules
import never_rules
import phone_rules
import pytest
import song_rules
import tag_rules
from spike import attack
from walk import Broken, Rules, Walk
from words import words
from braavos.bitasm import assemble
from braavos.byteasm import assemble as basm


def test_no_message_can_break_the_bus():
    found, _ = crowd_rules.listener()
    w = crowd_rules.walk(found)
    w.all()
    assert w.instructions == set(range(len(w.code)))        # and nothing of the program was left out


def test_the_program_before_is_refused_with_the_spike():
    """The clock taken for a one: the example is a word that begins with 110, and it does break the chip"""
    with pytest.raises(Broken) as e:
        crowd_rules.walk(crowd_rules.listener(crowd_rules.before())[0]).all()
    word = next(e.value.model[d].as_long() for d in e.value.model.decls() if str(d).startswith("portd"))
    assert 0x300 <= word < 0x380
    acks, changed, alive = attack(6, crowd_rules.before())
    assert acks[0] == 0 and changed and not alive


@pytest.mark.parametrize("address", [4, 0x33, 0x61])
def test_the_spike_does_nothing_now(address):
    assert attack(address)[1:] == (0, True)


def test_no_lesson_can_break_the_chip():
    w = lesson_rules.walk()
    edges = w.all()
    assert w.instructions == set(range(len(w.code))) - set(w.rules.data)
    assert edges["top", "top"][0] < 16 * 36                 # clocks: it is back before the next word can be there


def test_a_length_that_nobody_looks_at():
    with pytest.raises(Broken) as e:
        lesson_rules.walk(weak=True).all()
    header = [e.value.model[d].as_long() for d in e.value.model.decls() if str(d).startswith("portd")]
    assert any(h >> 8 == 0xB7 and h & 255 > 32 for h in header)


def test_words_of_a_small_listener():
    """Three bits, all eight words; and with an input that is always high only the one"""
    text = "wait rise l0\nin l1\nin l1\nin l1\npush"
    assert words(assemble(text), range(4))[0] == set(range(8))
    assert words(assemble(text), (2, 3))[0] == {7}


def walk(text, **k):
    code, labels = basm(text)
    z3 = lesson_rules.z3
    rules = dict(heads=dict(top=lambda s: z3.BoolVal(True)), stores=lambda a, v, b: z3.And(z3.UGE(a, 0x100), z3.ULT(a, 0x200)), ports={5: None}, reads={4: None})
    return Walk(code, labels, Rules(**{**rules, **k}))


@pytest.mark.parametrize("body, why", [
    ("in r1, 4\nandi r1, 0xFF\nli r2, 0x100\nadd r1, r2\nst r2, [r1]", None),
    ("in r1, 4\nli r2, 0x100\nadd r1, r2\nst r2, [r1]", "writes to a place that is not its own"),
    ("in r1, 4\nld r2, [r1]", "reads outside the memory"),
    ("out r1, 6", "writes port 0x6"),
    ("in r1, 6", "reads port 0x6"),
    ("in r1, 4\njr r1", "jumps to a place that nobody named"),
    ("in r1, 4\nbeq over\nhalt\nover: nop", "stops"),
    ("again: in r1, 4\nbeq again", "a loop without a head"),
    ("waitev 1", "sleeps"),
])
def test_what_the_walk_refuses(body, why):
    w = walk(f"b top\ntop: nop\n{body}\nb top")
    if why is None:
        w.all()
    else:
        with pytest.raises(Broken) as e:
            w.all()
        assert e.value.what == why


def reached(w):
    return w.instructions == set(range(len(w.code))) - set(w.rules.data)


def test_no_sound_can_break_the_chip():
    for job in phone_rules.programs(phone_rules.image, range(8, 15), (60, 1000)).values():
        w = phone_rules.walk(*job)
        w.all()
        assert reached(w)


@pytest.mark.parametrize("again", [False, True])
def test_no_device_can_break_the_song(again):
    listener = next(x for x, _ in song_rules.programs(song_rules.image, range(7), (60, 1000)).values() if bool(x.listen) == again)
    w = song_rules.walk(listener)
    w.all()
    assert reached(w)


@pytest.mark.parametrize("rules, line, why", [
    ("song", "digits+4", "what should hold at digit does not"),     # does not look whether all words are taken: the text runs on
    ("song", "poll+8", "writes to a place that is not its own"),    # the ring of 16 words without its end
    ("phone", "place+3", "what should hold at times does not")])     # looks for the wrong byte before the first one
def test_a_missing_instruction(rules, line, why):
    rules = dict(song=song_rules, phone=phone_rules)[rules]
    w, (name, k) = rules.walk(), line.split("+")
    code = list(w.code)
    code[w.labels[name] + int(k)] = 0xF000
    with pytest.raises(Broken) as e:
        rules.walk(code=code).all()
    assert e.value.what == why


@pytest.mark.parametrize("rules", [cable_rules, never_rules])
def test_nothing_on_the_wires_can_break_two_chips(rules):
    w = rules.walk()
    w.all()
    assert reached(w)


@pytest.mark.parametrize("role", [0, 1])
def test_any_cable_begins_as_the_proof_assumes(role):
    """Each wire knows its engine and has no message, and the program is the same at both ends"""
    ram, _, at, used = cable_rules.C.image(role)
    w = cable_rules.walk()
    assert [ram[at["WIRES"] + 8 * i + 7] for i in range(4)] == [0x8000 + 0x20 * i for i in range(4)]
    assert not any(ram[at["WIRES"] + 8 * i] for i in range(4))
    assert all(a == b for i, (a, b) in enumerate(zip(ram[:used], w.code)) if i not in w.rules.data)


def test_a_number_that_is_not_cut_to_eight_messages():
    old = "        andi r3, 7\n        ldi  r1, TXS\n        add  r3, r1\n        in   r1, BOX\n        st   r1, [r3+8]"
    with pytest.raises(Broken) as e:
        cable_rules.walk(change=((old, old.replace("7", "63", 1)),)).all()
    assert e.value.what == "writes to a place that is not its own"


@pytest.mark.parametrize("count, again", [(1, False), (3, True), (8, True)])
def test_no_phone_and_no_device_can_break_the_tag(count, again):
    w = tag_rules.walk(count, again)
    w.all()
    assert reached(w)


@pytest.mark.parametrize("old, new, why", [
    ("cmpi r2, 9                              ; longer", "cmpi r2, 11 ; longer", "what should hold at word does not"),          # a command too long for its place
    ("        cmpi r3, PAGES\n        bcc  wrong\n", "", "what should hold at sum does not"),                                   # a page behind the last one
    ("        andi r1, 15\n", "", "reads outside the memory"),                                                    # no figure, any word of the memory
])
def test_a_tag_that_does_not_look(old, new, why):
    with pytest.raises(Broken) as e:
        tag_rules.walk(2, change=((old, new),)).all()
    assert e.value.what == why

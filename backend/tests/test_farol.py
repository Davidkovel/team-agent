"""Farol without the brain: what is heard, the quick commands, the contacts found by name, the weather said."""
import asyncio
from types import SimpleNamespace

import pytest

from app import farol as F

PEOPLE = [{"name": "Gabriel Venturi", "phone": "351911111111", "last": 30, "photo": ""},
          {"name": "Gabriel Costa", "phone": "351922222222", "last": 50, "photo": ""},
          {"name": "Gabi Ramos", "phone": "351933333333", "last": 10, "photo": ""},
          {"name": "José Ângelo", "phone": "351944444444", "last": 5, "photo": ""},
          {"name": "José Silva", "phone": "351955555555", "last": 40, "photo": ""}]



@pytest.fixture(autouse=True)
def _contacts(monkeypatch):
    """The tests' own contacts, never the ones this Mac read from WhatsApp."""
    monkeypatch.setattr(F, "load_contacts", lambda: PEOPLE)


def test_the_wake_word_goes():
    assert F.clean("Farol, manda mensagem ao José") == "manda mensagem ao José"
    assert F.clean("ok farol próxima música") == "próxima música"
    assert F.clean("o Farol é fixe") == "o Farol é fixe"


def test_quick_commands_need_no_ai():
    assert F.fast("Próxima música!")["actions"] == [{"type": "music", "cmd": "next"}]
    assert F.fast("next song")["actions"][0]["cmd"] == "next"
    assert F.fast("pausa")["actions"][0]["cmd"] == "pause"
    assert F.fast("volume a 40")["actions"] == [{"type": "volume", "level": 40}]
    assert F.fast("baixa o volume")["actions"][0]["delta"] < 0
    assert F.fast("Qual é a previsão do tempo para amanhã?")["actions"] == [{"type": "weather", "day": 1}]
    assert F.fast("que horas são?")["say"].startswith("São ")
    assert F.fast("manda mensagem ao José a dizer que está a chover")["actions"][0]["type"] == "message"
    assert F.fast("não tenho tempo para isso") is None
    assert F.fast("responde aos e-mails dos clientes") is None


def test_yes_no_and_which_one():
    assert F.is_yes("Sim, manda") and F.is_yes("yes") and F.is_yes("pode")
    assert not F.is_yes("faz antes às oito") and not F.is_yes("não")
    assert F.is_no("não") and F.is_no("cancela isso") and not F.is_no("sim")
    assert F.ordinal("esse terceiro aí", 3) == 2 and F.ordinal("o último", 3) == 2 and F.ordinal("o 2", 3) == 1
    assert F.ordinal("o quinto", 3) is None and F.ordinal("esse", 3) is None


def test_contacts_by_name():
    assert [c["name"] for c in F.find_contacts("José Ângelo", PEOPLE)] == ["José Ângelo"]
    both = [c["name"] for c in F.find_contacts("o Gabriel", PEOPLE)]
    assert both == ["Gabriel Costa", "Gabriel Venturi"]   # the most recent chat first
    assert [c["name"] for c in F.find_contacts("gabriel venturi", PEOPLE)] == ["Gabriel Venturi"]
    assert F.find_contacts("Marta", PEOPLE) == []
    assert F.masked("351912345678") == "+351 91• ••• 678"


def test_the_brain_answer_is_read():
    out = F.parse('Aqui vai: {"say": "Feito.", "listen": false, "actions": [{"type": "music", "cmd": "next"}, {"type": "rm -rf"}]}')
    assert out["say"] == "Feito." and out["actions"] == [{"type": "music", "cmd": "next"}]
    assert F.parse("só texto")["say"] == "só texto"


def test_weather_is_said():
    f = {"current": {"temperature_2m": 14.4}, "daily": {"time": ["a", "b", "c"], "weather_code": [61, 0, 3],
         "temperature_2m_max": [16.2, 18, 17], "temperature_2m_min": [9.6, 8, 7], "precipitation_probability_max": [80, 0, 10]}}
    say, card = F.weather_say(f, 0, "Lisboa")
    assert say.startswith("Agora estão 14 graus em Lisboa, chuva fraca") and "80%" in say and card["max"] == 16
    say, _ = F.weather_say(f, 1, "")
    assert say.startswith("Amanhã: céu limpo, entre 8 e 18 graus") and "sem chuva" in say


def test_the_voice_reads_plain_sentences():
    assert F.spoken("**Feito** — mandei 👍 a mensagem: «olá»\n• um\n• dois") == "Feito, mandei a mensagem: olá, um, dois"
    assert F.spoken("• Primeiro ponto") == "Primeiro ponto"


# ------------------------------------------------------------------ the hands (15 Dec): opening, scrolling, clicking with no AI
CHROME = "app à frente: Google Chrome; página: YouTube"


def kinds(out):
    return [a["type"] for a in out["actions"]]


def test_open_is_instant_and_never_an_error():
    assert F.fast("Abre o YouTube")["actions"] == [{"type": "open_url", "url": "https://www.youtube.com"}]
    assert F.fast("Vai ao meu e-mail")["actions"][0]["url"] == "https://mail.google.com"
    assert F.fast("abre o chrome")["actions"][0] == {"type": "open_app", "name": "Google Chrome", "web": ""}
    assert F.fast("abre o Figma")["actions"] == [{"type": "open", "name": "Figma"}]
    assert F.fast("abre-me o instagram por favor")["actions"][0]["url"] == "https://www.instagram.com"
    assert F.fast("abre o gmail no safari")["actions"][0]["app"] == "Safari"
    assert F.fast("abre as tarefas", pages={"tarefas": "Tarefas"})["actions"] == [{"type": "hub", "page": "tarefas"}]
    out = F.fast("Abre o Chrome e vai ao YouTube")
    assert kinds(out) == ["open_app", "open_url"] and out["say"] == "" and out["show"]
    for brain in ("abre o ficheiro do cliente", "abre o whatsapp do Marco", "abre a encomenda do último cliente",
                  "procura o email do Marco", "escreve uma mensagem ao Marco", "manda mensagem ao Marco a dizer olá"):
        assert F.fast(brain) is None, brain


def test_youtube_and_search_keep_his_words():
    assert F.fast("põe um vídeo do MrBeast no YouTube")["actions"] == [{"type": "youtube", "query": "MrBeast"}]
    assert F.fast("pesquisa receitas de bolo no youtube")["actions"][0]["url"].endswith("search_query=receitas+de+bolo")
    assert F.fast("pesquisa o preço do bitcoin")["actions"] == [{"type": "search", "query": "preço do bitcoin"}]
    assert F.fast("Abre um vídeo no YouTube")["actions"][0] == {"type": "click", "what": "video", "nth": 0, "web": "https://www.youtube.com"}
    assert F.fast("escreve Olá, tudo bem?", CHROME)["actions"] == [{"type": "type", "text": "Olá, tudo bem?"}]


def test_scroll_only_where_something_scrolls():
    out = F.fast("desce um bocado", CHROME)
    assert out["actions"] == [{"type": "scroll", "dir": "down", "amount": "small"}] and out["listen"]
    assert F.fast("continua a descer até eu dizer para parar", CHROME)["actions"][0]["amount"] == "keep"
    assert F.fast("sobe para o topo", CHROME)["actions"][0]["amount"] == "top"
    assert kinds(F.fast("desce", "app à frente: Spotify")) == ["volume"]   # with the music in front it's the volume
    assert kinds(F.fast("desce")) == ["volume"]
    assert kinds(F.fast("sobe o volume", CHROME)) == ["volume"]
    assert F.fast("volta atrás", CHROME)["actions"] == [{"type": "keys", "combo": "cmd+left"}]
    assert F.fast("volta atrás")["actions"] == [{"type": "music", "cmd": "previous"}]


def test_after_a_scroll_more_and_stop():
    keep = {"dir": "down", "amount": "keep"}
    assert F.fast("para", CHROME, keep)["actions"] == [{"type": "scroll", "amount": "stop"}]
    assert F.fast("chega", CHROME, keep)["actions"][0]["amount"] == "stop"
    assert F.fast("mais rápido", CHROME, keep)["actions"] == [{"type": "scroll", "speed": 1}]
    small = {"dir": "down", "amount": "small"}
    assert F.fast("mais", CHROME, small)["actions"] == [{"type": "scroll", "dir": "down", "amount": "small"}]
    assert F.fast("mais para cima", CHROME, small)["actions"][0]["dir"] == "up"
    assert F.fast("para", CHROME, small)["actions"] == []   # nothing moving: not the music's pause


def test_click_close_tabs_keys():
    assert F.fast("abre o segundo vídeo", CHROME)["actions"][0]["nth"] == 1
    assert F.fast("clica em subscrever", CHROME)["actions"] == [{"type": "click", "text": "subscrever"}]
    assert F.fast("fecha isto", CHROME)["actions"] == [{"type": "keys", "combo": "cmd+w"}]
    assert F.fast("fecha o jogo")["actions"] == [{"type": "quit_app"}]
    assert F.fast("fecha o Spotify")["actions"] == [{"type": "quit_app", "name": "Spotify"}]
    assert kinds(F.fast("fecha o mac")) == ["lock"]
    assert F.fast("pausa o jogo")["actions"] == [{"type": "keys", "combo": "esc"}]
    assert kinds(F.fast("pausa o vídeo", CHROME)) == ["media"]
    assert F.fast("abre um separador novo", CHROME)["actions"] == [{"type": "keys", "combo": "cmd+t"}]
    assert F.fast("próximo separador", CHROME)["actions"] == [{"type": "keys", "combo": "ctrl+tab"}]
    assert kinds(F.fast("minimiza")) == ["hide"]


def test_parse_listens_after_a_question():
    out = F.parse('{"say": "Para quem?", "actions": [{"type": "scroll", "dir": "down", "amount": "page"}, {"type": "rm"}]}')
    assert out["listen"] and kinds(out) == ["scroll"]


def test_pause_with_a_video_in_front_is_the_video():
    yt = "app à frente: Google Chrome; janela: (3) Lo-fi beats - YouTube"
    assert F.fast("pausa", yt)["actions"] == [{"type": "media"}]
    assert F.fast("continua", yt)["actions"] == [{"type": "media"}]
    assert F.fast("pausa", "app à frente: Spotify")["actions"] == [{"type": "music", "cmd": "pause"}]


def test_scroll_stop_words_and_ordinals():
    yt = "app à frente: Google Chrome; janela: YouTube"
    assert F.fast("para de descer", yt)["actions"] == [{"type": "scroll", "amount": "stop"}]
    assert F.fast("vai descendo", yt)["actions"] == [{"type": "scroll", "dir": "down", "amount": "keep"}]
    assert F.fast("carrega no segundo", yt)["actions"][0] == {"type": "click", "what": "video", "nth": 1, "web": ""}
    assert F.fast("abre a primeira", yt)["actions"][0]["nth"] == 0
    assert F.fast("abre o segundo", "app à frente: Google Chrome; janela: Pesquisa Google") is None   # never an app «Segundo»


# 16 Dec, David: «disse para abrir a câmara e ele disse que abriu mas não fez nada», «entrar na chamada... tive de dizer a
# frase do botão», «pedi para ligar o vídeo que estava na lista e foi pesquisar», «pesquisou "abre o segundo video"».
DISCORD = "app à frente: Discord; janela: #geral | Servidor AMG"
SCREEN = [{"i": 0, "r": "botão", "t": "Entrar na chamada de voz"}, {"i": 1, "r": "botão", "t": "Ligar câmara"},
          {"i": 2, "r": "botão", "t": "Silenciar"}, {"i": 3, "r": "vídeo", "t": "MrBeast I Survived 100 Days"},
          {"i": 4, "r": "vídeo", "t": "Lofi beats to study"}, {"i": 5, "r": "link", "t": "Definições"}]


def test_a_call_app_in_front_owns_the_camera_and_the_call():
    assert F.fast("abre a câmara", DISCORD, None, None, SCREEN)["actions"] == [{"type": "click", "el": 1, "text": "Ligar câmara"}]
    assert F.fast("entra na chamada", DISCORD, None, None, SCREEN)["actions"][0]["el"] == 0
    assert F.fast("abre a câmara", DISCORD) is None            # no screen: the brain, never the Photo Booth
    assert F.fast("desliga a câmara", DISCORD, None, None, SCREEN) is None   # never «Ligar câmara» for «desliga»
    assert F.fast("abre a câmara", "app à frente: Finder")["actions"][0]["name"] == "Photo Booth"


def test_click_what_is_on_the_screen_or_ask_the_brain():
    assert F.fast("clica no botão entrar na chamada", "", None, None, SCREEN)["actions"][0]["el"] == 0
    assert F.fast("clica em definições", "", None, None, SCREEN)["actions"][0]["el"] == 5
    assert F.fast("clica em coisa nenhuma", "", None, None, SCREEN) is None
    assert F.fast("clica em definições")["actions"] == [{"type": "click", "text": "definições"}]   # no screen: by its text


def test_videos_on_the_screen_are_clicked_never_searched():
    yt = "app à frente: Google Chrome; janela: YouTube"
    for said, n in [("abre o segundo vídeo", 1), ("liga o vídeo que está na lista", 0), ("abre o vídeo número dois", 1),
                    ("abre o terceiro vídeo da lista", 2), ("põe o vídeo que aparece aí", 0),
                    ("abre-me o segundo vídeo que está aí na lista", 1), ("abre o último vídeo", -1)]:
        a = F.fast(said, yt)["actions"][0]
        assert (a["type"], a["what"], a["nth"]) == ("click", "video", n), said
    assert F.fast("liga o vídeo", yt) is None                      # the one already open: the brain (play)
    a = F.fast("abre o vídeo do mrbeast", yt, None, None, SCREEN)["actions"][0]
    assert (a["el"], a["video"]) == (3, True)


def test_stay_listening_unless_something_now_plays():
    yt = "app à frente: Google Chrome; janela: YouTube"
    assert F.stay("abre o segundo vídeo", F.fast("abre o segundo vídeo", yt), yt) is False
    assert F.stay("entra na chamada", F.fast("entra na chamada", DISCORD, None, None, SCREEN), DISCORD) is False
    assert F.stay("abre as tarefas", {"actions": [{"type": "hub", "page": "tarefas"}]}) is True
    assert F.stay("põe música", {"actions": [{"type": "music", "cmd": "play"}]}) is False
    assert F.stay("o quê?", {"listen": True, "actions": [{"type": "youtube", "query": "x"}]}) is True


def test_the_fallback_never_searches_the_screen():
    from app.routers.farol import _fallback
    assert _fallback("abre o segundo vídeo")["actions"][0]["nth"] == 1
    assert _fallback("clica nesse botão")["actions"] == []
    assert _fallback("abre o discord")["actions"]                    # an app still opens without the brain


# ------------------------------------------------------------------ calls, messages and the questions with options
ME = SimpleNamespace(id=999, username="teste", display_name="David")


def test_calls_are_understood_without_the_brain():
    a = F.fast("liga ao Gabriel Costa pelo FaceTime")["actions"][0]
    assert (a["type"], a["to"], a["via"]) == ("call", "Gabriel Costa", "facetime")
    assert F.fast("liga-me à Gabi")["actions"][0]["via"] == ""                       # how: asked on the card
    assert F.fast("faz uma videochamada ao José")["actions"][0]["via"] == "facetime"
    assert F.fast("liga ao José por áudio")["actions"][0]["via"] == "facetime_audio"
    assert F.fast("telefona ao Gabriel")["actions"][0]["via"] == "phone"
    assert F.fast("liga ao José pelo WhatsApp")["actions"][0]["via"] == "whatsapp"
    assert F.fast("liga para o 912 345 678")["actions"][0]["to"] == "912 345 678"
    for not_a_call in ("liga a câmara", "liga a luz", "liga o wifi", "liga ao Kovel pelo FaceTime", "chama o Uber"):
        assert F.fast(not_a_call) is None, not_a_call                                  # the brain decides
    yt = "app à frente: Google Chrome; janela: YouTube"
    assert F.fast("liga o vídeo que está na lista", yt)["actions"][0]["what"] == "video"


def test_messages_are_understood_without_the_brain():
    a = F.fast("manda mensagem à Gabi a dizer que chego às 8")["actions"][0]
    assert (a["type"], a["to"], a["app"], a["dictated"]) == ("message", "Gabi", "whatsapp", True)
    assert "chego às 8" in a["text"]
    assert F.fast("manda uma mensagem ao Gabriel Costa")["actions"][0]["text"] == ""   # «o que eu mando?»
    assert F.fast("manda um SMS à Gabi a dizer olá")["actions"][0]["app"] == "imessage"
    assert F.fast("pergunta à Gabi se vem jantar")["actions"][0]["text"].startswith("pergunta")
    assert F.fast("diz ao José que já saí")["actions"][0]["to"] == "José"
    for not_a_message in ("diz-me as horas", "diz a verdade", "manda mensagem ao Marco a dizer olá"):
        assert F.fast(not_a_message) is None, not_a_message
    assert F.fast("salta o anúncio")["actions"] == [{"type": "skip_ad"}]


def test_options_are_read_and_chosen():
    out = F.parse('{"say": "Queres para hoje ou amanhã?", "options": ["Hoje à noite", "Amanhã de manhã", "Sábado"]}')
    assert out["options"] == ["Hoje à noite", "Amanhã de manhã", "Sábado"] and out["listen"]
    assert F.option_of("a segunda", out["options"]) == 1
    assert F.option_of("amanhã de manhã", out["options"]) == 1
    assert F.option_of("sábado", out["options"]) == 2
    assert F.option_of("uma coisa completamente diferente", out["options"]) is None
    assert F.parse('{"say": "Ok", "options": ["só uma"]}')["options"] == []


def test_a_call_asks_which_one_and_how():
    from app.routers import farol as R
    R.PENDING.pop(ME.id, None)
    out = asyncio.run(R._finish(ME, {"actions": [{"type": "call", "to": "Gabriel", "via": ""}]}))
    assert out["card"]["kind"] == "choose" and out["card"]["title"] == "Qual Gabriel?" and out["listen"]
    assert [o["name"] for o in out["card"]["options"]] == ["Gabriel Costa", "Gabriel Venturi"]   # the latest first
    out = asyncio.run(R._turn(ME, None, "o segundo", None, "mac", ""))
    assert out["card"]["app"] == "call" and out["card"]["title"] == "Como ligo?"
    assert [o["icon"] for o in out["card"]["options"]][0] == "video.fill"
    out = asyncio.run(R._turn(ME, None, "pelo WhatsApp", None, "mac", ""))
    a = out["actions"][0]
    assert (a["type"], a["via"], a["phone"]) == ("call", "whatsapp", "351911111111")
    assert ME.id not in R.PENDING
    out = asyncio.run(R._finish(ME, {"actions": [{"type": "call", "to": "Gabi Ramos", "via": "facetime"}]}))
    assert out["actions"][0]["via"] == "facetime" and "FaceTime" in out["say"]          # all said: it rings at once
    out = asyncio.run(R._finish(ME, {"actions": [{"type": "call", "to": "Kovel", "via": "facetime"}]}))
    assert "Não encontrei" in out["say"] and not out["actions"]


def test_an_imessage_is_confirmed_then_sent(monkeypatch):
    from app.routers import farol as R
    R.PENDING.pop(ME.id, None)
    out = asyncio.run(R._finish(ME, {"actions": [{"type": "message", "to": "Gabi", "text": "Já saí!", "app": "imessage"}]}))
    assert out["card"]["kind"] == "confirm" and out["card"]["app"] == "imessage"
    out = asyncio.run(R._turn(ME, None, "sim", None, "mac", ""))
    assert out["actions"][0] == {"type": "imessage_send", "phone": "351933333333", "text": "Já saí!", "name": "Gabi Ramos"}


def test_the_brains_options_go_back_to_it(monkeypatch):
    from app.routers import farol as R
    R.PENDING.pop(ME.id, None)
    out = asyncio.run(R._finish(ME, {"say": "Faço o site agora. Queres escuro ou claro?", "listen": True,
                                     "options": ["Escuro", "Claro"], "actions": []}))
    assert out["card"] == {"kind": "choose", "app": "ask", "title": "Queres escuro ou claro?",
                           "options": [{"name": "Escuro"}, {"name": "Claro"}]}
    heard = []

    async def brain(user, db, text, device, here, screen=None):
        heard.append(text)
        return {"say": "Escuro, então.", "actions": []}
    monkeypatch.setattr(R, "_brain", brain)
    out = asyncio.run(R._turn(ME, None, "", 0, "mac", ""))
    assert heard == ["Escuro"] and out["said"] == "Escuro"


def test_the_brain_out_says_why():
    from app.routers.farol import _fallback
    out = _fallback("o que achas do plano", "Claude AI usage limit reached|1765900800")
    assert "limite" in out["say"] and "volta às" in out["say"] and not out["listen"]
    assert "sessão" in _fallback("olá", "Invalid API key · Please run /login")["say"]
    assert _fallback("olá", "")["say"].endswith("?")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Tricks, the calendar and the pictures of a test live in its own folder, never in this Mac's."""
    monkeypatch.setattr(F, "TRICKS", tmp_path / "truques.json")
    monkeypatch.setattr(F, "AGENDA", tmp_path / "agenda.json")
    monkeypatch.setattr(F, "EYES", tmp_path / "olhos")
    return tmp_path


def test_a_trick_is_taught_used_and_forgotten(home):
    out = F.fast("Quando eu estalar os dedos, carrega em enviar")
    assert out["actions"] == [{"type": "tricks", "sounds": ["snap"]}] and "estalares os dedos" in out["say"]
    F.fast("sempre que eu disser bom dia abre o Gmail")
    assert F.trick_for(sound="snap") == "carrega em enviar"
    assert F.trick_for(text="Bom dia!") == "abre o Gmail"
    assert "Sei 2" in F.fast("que truques sabes")["say"]
    assert F.fast("esquece o truque dos dedos")["actions"] == [{"type": "tricks", "sounds": []}]
    assert F.trick_for(sound="snap") == "" and F.sounds() == []
    assert F.fast("quando chegar a casa lembra-me de ligar ao Marco") is None   # not a trick: the brain's


def test_the_agenda_is_said_without_the_brain(home):
    from datetime import datetime, timedelta
    day = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    assert F.fast("o que tenho amanhã") is None or "calendário" in F.fast("o que tenho amanhã")["say"].lower()
    F.save_agenda([{"id": "A", "title": "Reunião com o Marco", "start": f"{day}T10:00", "end": f"{day}T11:00"},
                   {"id": "B", "title": "Dentista", "start": f"{day}T15:30", "end": f"{day}T16:00"}])
    out = F.fast("o que tenho amanhã")
    assert out["say"] == "Amanhã tens duas coisas: às 10, Reunião com o Marco; às 15 e 30, Dentista."
    assert "[E2]" in F.agenda_for_brain() and F.event_ref(2)["id"] == "B" and F.event_ref(9) is None


def test_the_eyes_the_pace_the_print_and_the_pointing():
    screen = [{"i": 0, "r": "botão", "t": "Enviar"}, {"i": 1, "r": "campo", "t": "Pesquisar"}]
    assert F.fast("lê o que está escrito nesta folha")["actions"] == [{"type": "look", "src": "camera"}]
    assert F.fast("o que achas deste gráfico")["actions"] == [{"type": "look", "src": "screen"}]
    assert F.fast("o que devo priorizar no meu email", "app à frente: Google Chrome; janela: Inbox")["actions"][-1]["type"] == "look"
    assert F.fast("mexe-te mais devagar")["actions"] == [{"type": "speed", "pace": "slow"}]
    assert F.fast("tira um print do ecrã todo")["actions"] == [{"type": "shot", "what": "screen"}]
    assert F.fast("onde está o botão de enviar", screen=screen)["actions"] == [{"type": "point", "el": 0, "text": "Enviar"}]


def test_only_its_own_pictures_are_shown_to_the_brain(home):
    pic = F.keep_eyes(b"\x89PNG fake" * 200, "png")
    assert F.eyes([str(pic), "/etc/passwd", str(home / "x.png")]) == [pic]
    assert F.eyes([], "data:image/jpeg;base64," + "/9j/" * 600)[0].suffix == ".jpg"


def test_a_mail_is_read_before_it_goes(monkeypatch):
    from app.routers import farol as R
    R.PENDING.pop(ME.id, None)
    out = asyncio.run(R._finish(ME, {"actions": [{"type": "mail", "to": "ana@x.pt", "subject": "Gráfico", "body": "Olá Ana", "paste": True}]}))
    assert out["card"]["kind"] == "confirm" and out["listen"] and out["actions"][0]["paste"] is True
    out = asyncio.run(R._turn(ME, None, "sim", None, "mac", ""))
    assert out["actions"] == [{"type": "mail_send"}]


def test_an_event_is_deleted_only_after_a_yes(home):
    from app.routers import farol as R
    R.PENDING.pop(ME.id, None)
    F.save_agenda([{"id": "A", "title": "Dentista", "start": "2026-12-18T15:30", "end": "2026-12-18T16:00"}])
    out = asyncio.run(R._finish(ME, {"actions": [{"type": "delete_event", "ev": 1}]}))
    assert out["say"] == "Apago «Dentista», 18/12 às 15:30?" and not out["actions"]
    out = asyncio.run(R._turn(ME, None, "sim", None, "mac", ""))
    assert out["actions"][0]["type"] == "delete_event" and out["actions"][0]["id"] == "A"
    out = asyncio.run(R._finish(ME, {"actions": [{"type": "move_event", "ev": 1, "start": "2026-12-19T10:00"}]}))
    assert out["actions"][0]["id"] == "A"


def test_the_phone_looks_with_its_camera():
    from app.routers.farol import _route
    out = _route({"say": "", "actions": [{"type": "open_url", "url": "x"}, {"type": "look", "src": "screen"}]}, "phone")
    assert out["actions"] == [{"type": "look", "src": "camera"}] and "📷" in out["say"]


def test_the_voice_starts_with_the_first_sentence():
    assert F.parts("Claro. Um ETF é um fundo cotado em bolsa.") == ["Claro.", "Um ETF é um fundo cotado em bolsa."]
    assert F.parts("Feito!") == ["Feito!"]
    assert F.parts("Custa 3.5 euros e chega amanhã.") == ["Custa 3.5 euros e chega amanhã."]
    assert F.parts("") == []


def test_the_say_is_read_while_the_brain_writes(monkeypatch):
    from app import farol_mind as mind
    from app.routers import farol as R
    assert mind.say_so_far('{"say": "Já vejo. O cli') == ("Já vejo. O cli", False)
    assert mind.say_so_far('{"say": "Diz \\"olá\\".", "listen"') == ('Diz "olá".', True)
    assert mind.say_so_far('{"say": "Meio \\') == ("Meio ", False)
    assert mind.say_so_far('{"listen": false') == ("", False)
    made = []
    monkeypatch.setattr(F, "voice_soon", made.append)
    ahead = R._ahead("mac")
    for raw in ['{"say": "Mar', '{"say": "Marco já. Ama', '{"say": "Marco já. Amanhã às dez?", "li', '{"say": "Marco já. Amanhã às dez?", "listen": true}']:
        ahead(raw)
    assert made == ["Marco já.", "Amanhã às dez?"]
    made.clear()
    phone = R._ahead("phone")
    phone('{"say": "Olá. Tudo')
    phone('{"say": "Olá. Tudo bem.", "x')
    assert made == ["Olá. Tudo bem."]


def test_a_question_he_was_still_saying_leaves_the_history(monkeypatch, tmp_path):
    from app.routers import farol as R
    monkeypatch.setattr(F, "HOME", tmp_path)
    R.remember(ME, "abre o", {"say": "Abro o quê?"}, "mac")
    R._redo(ME, "abre o")   # already answered: out of the history
    assert R.history(ME) == []
    R._redo(ME, "marca uma")   # still being answered: not remembered when it ends
    assert "marca uma" in R._CUT[ME.id]
    R.remember(ME, "que horas são", {"say": "Dez e meia, já de noite."}, "mac")
    R._was_cut(ME)
    assert R.history(ME)[-1]["cut"] is True
    assert "interrompeu-te aqui" in R._talk(ME)


def test_briefing_says_where_things_stand():
    say = F.briefing("Marco", 10, ["Ligar às escolas", "Outra"], [], [{"name": "widget", "state": "question"}])
    assert say == "Bom dia, Marco. O Claude está à tua espera em «widget». Tens 2 tarefas abertas; a primeira é «Ligar às escolas». Em que pegamos?"
    assert F.briefing("Marco", 2, [], [], []) == "Boa noite, Marco. Não tens tarefas abertas. Em que pegamos?"

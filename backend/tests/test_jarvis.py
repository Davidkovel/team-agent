"""Jarvis without the brain: what is heard, the quick commands, the contacts found by name, the weather said."""
from app import jarvis as J

PEOPLE = [{"name": "Gabriel Venturi", "phone": "351911111111", "last": 30, "photo": ""},
          {"name": "Gabriel Costa", "phone": "351922222222", "last": 50, "photo": ""},
          {"name": "Gabi Ramos", "phone": "351933333333", "last": 10, "photo": ""},
          {"name": "José Ângelo", "phone": "351944444444", "last": 5, "photo": ""},
          {"name": "José Silva", "phone": "351955555555", "last": 40, "photo": ""}]


def test_the_wake_word_goes():
    assert J.clean("Jarvis, manda mensagem ao José") == "manda mensagem ao José"
    assert J.clean("ok jarvis próxima música") == "próxima música"
    assert J.clean("o Jarvis é fixe") == "o Jarvis é fixe"


def test_quick_commands_need_no_ai():
    assert J.fast("Próxima música!")["actions"] == [{"type": "music", "cmd": "next"}]
    assert J.fast("next song")["actions"][0]["cmd"] == "next"
    assert J.fast("pausa")["actions"][0]["cmd"] == "pause"
    assert J.fast("volume a 40")["actions"] == [{"type": "volume", "level": 40}]
    assert J.fast("baixa o volume")["actions"][0]["delta"] < 0
    assert J.fast("Qual é a previsão do tempo para amanhã?")["actions"] == [{"type": "weather", "day": 1}]
    assert J.fast("que horas são?")["say"].startswith("São ")
    assert J.fast("manda mensagem ao José a dizer que está a chover") is None
    assert J.fast("não tenho tempo para isso") is None
    assert J.fast("responde aos e-mails dos clientes") is None


def test_yes_no_and_which_one():
    assert J.is_yes("Sim, manda") and J.is_yes("yes") and J.is_yes("pode")
    assert not J.is_yes("faz antes às oito") and not J.is_yes("não")
    assert J.is_no("não") and J.is_no("cancela isso") and not J.is_no("sim")
    assert J.ordinal("esse terceiro aí", 3) == 2 and J.ordinal("o último", 3) == 2 and J.ordinal("o 2", 3) == 1
    assert J.ordinal("o quinto", 3) is None and J.ordinal("esse", 3) is None


def test_contacts_by_name():
    assert [c["name"] for c in J.find_contacts("José Ângelo", PEOPLE)] == ["José Ângelo"]
    both = [c["name"] for c in J.find_contacts("o Gabriel", PEOPLE)]
    assert both == ["Gabriel Costa", "Gabriel Venturi"]   # the most recent chat first
    assert [c["name"] for c in J.find_contacts("gabriel venturi", PEOPLE)] == ["Gabriel Venturi"]
    assert J.find_contacts("Marta", PEOPLE) == []
    assert J.masked("351912345678") == "+351 91• ••• 678"


def test_the_brain_answer_is_read():
    out = J.parse('Aqui vai: {"say": "Feito.", "listen": false, "actions": [{"type": "music", "cmd": "next"}, {"type": "rm -rf"}]}')
    assert out["say"] == "Feito." and out["actions"] == [{"type": "music", "cmd": "next"}]
    assert J.parse("só texto")["say"] == "só texto"


def test_weather_is_said():
    f = {"current": {"temperature_2m": 14.4}, "daily": {"time": ["a", "b", "c"], "weather_code": [61, 0, 3],
         "temperature_2m_max": [16.2, 18, 17], "temperature_2m_min": [9.6, 8, 7], "precipitation_probability_max": [80, 0, 10]}}
    say, card = J.weather_say(f, 0, "Lisboa")
    assert say.startswith("Agora estão 14 graus em Lisboa, chuva fraca") and "80%" in say and card["max"] == 16
    say, _ = J.weather_say(f, 1, "")
    assert say.startswith("Amanhã: céu limpo, entre 8 e 18 graus") and "sem chuva" in say


def test_the_voice_reads_plain_sentences():
    assert J.spoken("**Feito** — mandei 👍 a mensagem: «olá»\n• um\n• dois") == "Feito, mandei a mensagem: olá, um, dois"
    assert J.spoken("• Primeiro ponto") == "Primeiro ponto"

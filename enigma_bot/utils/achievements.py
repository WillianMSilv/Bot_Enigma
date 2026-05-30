ACHIEVEMENTS: dict[str, tuple[str, str, str]] = {
    "primeiro_passo":  ("👣", "Primeiro Passo",        "Resolveu o primeiro enigma"),
    "relampago":       ("⚡", "Relâmpago",              "Resolveu um enigma em menos de 1 minuto"),
    "puro_intelecto":  ("🧠", "Puro Intelecto",         "Resolveu um enigma sem nenhuma dica"),
    "decifrador":      ("🔓", "Decifrador",             "Resolveu 10 enigmas"),
    "inv_sombrio":     ("🔍", "Investigador Sombrio",   "Resolveu 25 enigmas"),
    "enigmatista":     ("🗝️", "Enigmatista",            "Resolveu 50 enigmas"),
    "mestre_sombras":  ("🌑", "Mestre das Sombras",     "Resolveu 75 enigmas"),
    "oraculo":         ("🔮", "Oráculo",                "Resolveu 100 enigmas"),
}

MILESTONE_ACHIEVEMENTS = [
    (1,   "primeiro_passo"),
    (10,  "decifrador"),
    (25,  "inv_sombrio"),
    (50,  "enigmatista"),
    (75,  "mestre_sombras"),
    (100, "oraculo"),
]


def check_eligible(total_solved: int, time_to_solve: float, hint_count: int) -> list[str]:
    """
    Retorna as conquistas que o jogador é elegível após esta solução.
    Usa >= em todos os thresholds — award_achievement é idempotente e ignora duplicatas.
    """
    keys = []

    for threshold, key in MILESTONE_ACHIEVEMENTS:
        if total_solved >= threshold:
            keys.append(key)

    if time_to_solve < 60:
        keys.append("relampago")
    if hint_count == 0:
        keys.append("puro_intelecto")

    return keys

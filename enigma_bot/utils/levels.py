LEVELS = [
    (0,   1,  "Novato",         "⬜"),
    (3,   2,  "Curioso",        "🔵"),
    (8,   3,  "Aprendiz",       "🟢"),
    (15,  4,  "Rastreador",     "🟡"),
    (25,  5,  "Decifrador",     "🟠"),
    (40,  6,  "Analista",       "🔴"),
    (60,  7,  "Detetive",       "🟣"),
    (85,  8,  "Especialista",   "⭐"),
    (115, 9,  "Mestre",         "🌟"),
    (150, 10, "Grão-Mestre",    "💫"),
    (200, 11, "Oráculo",        "✨"),
]


def get_level_info(score: int) -> dict:
    idx = 0
    for i, (threshold, *_) in enumerate(LEVELS):
        if score >= threshold:
            idx = i

    threshold, level_num, name, icon = LEVELS[idx]

    if idx + 1 < len(LEVELS):
        next_threshold, _, next_name, _ = LEVELS[idx + 1]
        progress = score - threshold
        needed = next_threshold - threshold
        filled = round((progress / needed) * 12)
        bar = "█" * filled + "░" * (12 - filled)
        next_info = f"`{bar}` {progress}/{needed} pts → **{next_name}**"
    else:
        next_info = "Nível máximo atingido! ✨"

    return {
        "level":    level_num,
        "name":     name,
        "icon":     icon,
        "next_info": next_info,
    }

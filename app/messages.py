"""What patients read, in their own language. A clinic can change every line in Settings.

No message ever names an illness or a tablet.
"""
from __future__ import annotations

import re

WORDS: dict[str, dict[str, str]] = {
    "booked": {
        "en": "{clinic}\nToken {token}, {name}\n{doctor}\n{date}, come at {time}\nShow the QR at the counter.\nSee the queue live: {link}",
        "ta": "{clinic}\nடோக்கன் {token}, {name}\n{doctor}\n{date}, {time} மணிக்கு வாருங்கள்\nQR-ஐ கவுண்டரில் காட்டவும்.\nவரிசையை நேரலையில் பாருங்கள்: {link}",
        "te": "{clinic}\nటోకెన్ {token}, {name}\n{doctor}\n{date}, {time} కు రండి\nQR ను కౌంటర్‌లో చూపండి.\nక్యూ లైవ్‌లో చూడండి: {link}"},
    "link": {
        "en": "{clinic}\nYou called us. Book your token here, it takes one minute: {link}\nOr reply BOOK.",
        "ta": "{clinic}\nநீங்கள் எங்களை அழைத்தீர்கள். இங்கே டோக்கன் பெறுங்கள்: {link}\nஅல்லது BOOK என்று பதில் அனுப்புங்கள்.",
        "te": "{clinic}\nమీరు మాకు కాల్ చేశారు. ఇక్కడ టోకెన్ తీసుకోండి: {link}\nలేదా BOOK అని రిప్లై ఇవ్వండి."},
    "come_now": {
        "en": "{name}, please come now. {before} people are before you. Token {token}, {clinic}.",
        "ta": "{name}, இப்போது வாருங்கள். உங்களுக்கு முன் {before} பேர். டோக்கன் {token}, {clinic}.",
        "te": "{name}, ఇప్పుడు రండి. మీ ముందు {before} మంది ఉన్నారు. టోకెన్ {token}, {clinic}."},
    "late": {
        "en": "{doctor} is late by {minutes} minutes. Token {token}: please come at {time}. {clinic}",
        "ta": "{doctor} {minutes} நிமிடம் தாமதம். டோக்கன் {token}: {time} மணிக்கு வாருங்கள். {clinic}",
        "te": "{doctor} {minutes} నిమిషాలు ఆలస్యం. టోకెన్ {token}: {time} కు రండి. {clinic}"},
    "leave": {
        "en": "{doctor} is on leave on {date}. Your token {token} is cancelled. To choose another day, reply BOOK. {clinic}",
        "ta": "{doctor} {date} அன்று விடுமுறை. உங்கள் டோக்கன் {token} ரத்து. வேறு நாள் தேர்வு செய்ய BOOK என்று பதில் அனுப்புங்கள். {clinic}",
        "te": "{doctor} {date} న సెలవులో ఉన్నారు. మీ టోకెన్ {token} రద్దయింది. వేరే రోజు కోసం BOOK అని రిప్లై ఇవ్వండి. {clinic}"},
    "cancelled": {
        "en": "Token {token} on {date} is cancelled. {clinic}",
        "ta": "{date} டோக்கன் {token} ரத்து செய்யப்பட்டது. {clinic}",
        "te": "{date} టోకెన్ {token} రద్దయింది. {clinic}"},
    "slip": {
        "en": "{name}, this is a photo of your slip of {date}. {clinic}",
        "ta": "{name}, இது உங்கள் {date} சீட்டின் போட்டோ. {clinic}",
        "te": "{name}, ఇది మీ {date} చీటీ ఫోటో. {clinic}"},
    "reminder": {
        "en": "{name}, your next visit to {doctor} is on {date}. {clinic}",
        "ta": "{name}, {doctor} அவர்களிடம் உங்கள் அடுத்த வருகை {date}. {clinic}",
        "te": "{name}, {doctor} దగ్గర మీ తర్వాతి విజిట్ {date}. {clinic}"},
    "new_date": {
        "en": "{name}, we did not see you for your next visit on {date}. Do you want a new date with {doctor}? {clinic}",
        "ta": "{name}, {date} அன்று நீங்கள் வரவில்லை. {doctor} அவர்களிடம் புதிய தேதி வேண்டுமா? {clinic}",
        "te": "{name}, {date} న మీరు రాలేదు. {doctor} దగ్గర కొత్త తేదీ కావాలా? {clinic}"},
    "missed": {
        "en": "{name}, we did not see you today. Reply BOOK for another token. {clinic}",
        "ta": "{name}, இன்று நீங்கள் வரவில்லை. வேறு டோக்கனுக்கு BOOK என்று பதில் அனுப்புங்கள். {clinic}",
        "te": "{name}, ఈరోజు మీరు రాలేదు. వేరే టోకెన్ కోసం BOOK అని రిప్లై ఇవ్వండి. {clinic}"},
}

# added below the message, because the answers 1, 2 and 3 must always mean the same
CHOICES: dict[str, dict[str, str]] = {
    "reminder": {"en": "Reply with a number:\n1. Book for me\n2. Another day\n3. Not coming",
                 "ta": "எண்ணை அனுப்புங்கள்:\n1. எனக்கு டோக்கன் போடுங்கள்\n2. வேறு நாள்\n3. வரவில்லை",
                 "te": "నంబర్ పంపండి:\n1. నాకు బుక్ చేయండి\n2. వేరే రోజు\n3. రావడం లేదు"},
    "new_date": {"en": "Reply with a number:\n1. Give me a new date\n2. No, thank you",
                 "ta": "எண்ணை அனுப்புங்கள்:\n1. புதிய தேதி வேண்டும்\n2. வேண்டாம், நன்றி",
                 "te": "నంబర్ పంపండి:\n1. కొత్త తేదీ కావాలి\n2. వద్దు, ధన్యవాదాలు"},
}


def allowed(key: str) -> set[str]:
    if key not in WORDS:
        raise ValueError(f"Unknown message: {key}")
    return set(re.findall(r"\{(\w+)\}", WORDS[key]["en"]))


def write(key: str, lang: str, texts: dict, **values) -> str:
    own = (texts.get(key) or {}).get(lang)
    text = own or WORDS[key].get(lang) or WORDS[key]["en"]
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], "")), text)

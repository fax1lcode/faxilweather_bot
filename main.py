import json
import logging
import os
import threading
from datetime import datetime
from time import sleep
from zoneinfo import ZoneInfo

import requests
import telebot
from dotenv import load_dotenv

os.makedirs("logs", exist_ok=True)
errors = logging.FileHandler("logs/errors.txt", encoding="utf-8")
errors.setLevel(logging.ERROR)
logging.basicConfig(level=logging.INFO, format="%(asctime)s, %(levelname)s, %(message)s", handlers=[logging.StreamHandler(), logging.FileHandler("logs/logs.txt", encoding="utf-8"), errors])


def clothes(temp):
    if temp < -10:
        return "Лучше будет надеть пуховик, шапку и перчатки."
    elif temp < 0:
        return "Лучше будет надеть куртку, шапку и перчатки."
    elif temp < 10:
        return "Лучше будет надеть куртку и тонкую шапку."
    elif temp < 20:
        return "Лучше будет надеть кофту и/или ветровку(по погоде)."
    else:
        return "Лучше будет надеть лёгкую одежду и много пить воды."


def school_round(x):
    if x >= 0:
        return int(x + 0.5)
    else:
        return int(x - 0.5)


def kind_word(temp):
    if temp < 0:
        return "снегопад"
    elif temp == 0:
        return "снег с дождём"
    else:
        return "дождь"


def wind_word(wind):
    if wind <= 2:
        return "почти без ветра"
    elif wind <= 6:
        return "слабый ветер"
    elif wind <= 11:
        return "ощутимый ветер"
    elif wind <= 17:
        return "сильный ветер"
    elif wind <= 24:
        return "очень сильный ветер"
    else:
        return "ураганный ветер"


def rain_word(rain, kind):
    if rain == 0:
        return "без осадков"
    elif rain <= 0.1:
        return f"очень слабый {kind}"
    elif rain <= 0.4:
        return f"слабый {kind}"
    elif rain <= 2.6:
        return f"умеренный {kind}"
    elif rain <= 7.6:
        return f"сильный {kind}"
    else:
        return f"очень сильный {kind}"


def get_forecast(lat, lon):
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": "temperature_2m,wind_speed_10m,precipitation,precipitation_probability",
        "timezone": "auto",
        "forecast_days": 1,
        "wind_speed_unit": "ms",
    }
    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()
    return response.json()


def day_forecast(lat, lon):
    data = get_forecast(lat, lon)
    temps = data["hourly"]["temperature_2m"][9:19]
    winds = data["hourly"]["wind_speed_10m"][9:19]
    temp_min = school_round(min(temps))
    temp_max = school_round(max(temps))
    wind_max = school_round(max(winds))
    realwind = wind_word(wind_max)
    rains = data["hourly"]["precipitation"]
    rain_text = "Осадков не ожидается."
    for hour in range(9, 19):
        if rains[hour] > 0:
            temp = school_round(data["hourly"]["temperature_2m"][hour])
            kind = kind_word(temp)
            probability = (data["hourly"]["precipitation_probability"][hour])
            realrain = rain_word(rains[hour], kind)
            rain_text = f"Ожидается {realrain} ({rains[hour]} мм) в {hour}:00, вероятность {probability}%"
            break
    text = f"Днем будет от {temp_min} до {temp_max}, ветер до {wind_max} м/с ({realwind})."
    return f"{text} {rain_text}"


def find_city(name):
    url = "https://geocoding-api.open-meteo.com/v1/search"
    params = {
        "name": name,
        "count": 100,
        "language": "ru",
        "countryCode": "RU"
    }
    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()
    data = response.json()
    if "results" not in data:
        return None
    return data["results"]


def search_place(name, region):
    url = "https://nominatim.openstreetmap.org/search"
    params = {
        "q": f"{name}, {region}",
        "format": "json",
        "countrycodes": "ru",
        "accept-language": "ru"
    }
    headers = {"User-Agent": "faxilweather-bot"}
    response = requests.get(url, params=params, headers=headers, timeout=10)
    response.raise_for_status()
    places = response.json()
    settlements = []
    for place in places:
        if place["addresstype"] in ["city", "town", "village", "hamlet"]:
            settlements.append(place)
    return settlements


def get_weather(city, lat, lon):
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
    "latitude": lat,
    "longitude": lon,
    "current": "temperature_2m,wind_speed_10m,precipitation",
    "wind_speed_unit": "ms",
}
    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()
    data = response.json()

    temp = school_round(data["current"]["temperature_2m"])
    kind = kind_word(temp)
    wind = school_round(data["current"]["wind_speed_10m"])
    realwind = wind_word(wind)
    rain = data["current"]["precipitation"]
    realrain = rain_word(rain,kind)

    return f"Сейчас в населённом пункте {city} {temp}°C, ветер: {wind} м/с ({realwind}), осадки: {realrain} ({rain} мм). {clothes(temp)}"

load_dotenv()
token = os.getenv("BOT_TOKEN")

bot = telebot.TeleBot(token)
cities = {}
waiting = {}
adding = set()
choices = {}
to_delete = {}
saved = {}
alerts = {}
timezones = {}
foundcity = "Твой населённый пункт найден! Теперь можешь написать /weather, чтобы узнать погоду:"
writecitypls = "Сначала напиши свой населённый пункт:"

def save_data():
    data = {"cities": cities, "saved": saved, "alerts": alerts}
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def load_data():
    if not os.path.exists("data.json"):
        return
    with open("data.json", encoding="utf-8") as f:
        data = json.load(f)
    for chat_id, city in data["cities"].items():
        cities[int(chat_id)] = tuple(city)
    for chat_id, places in data["saved"].items():
        saved[int(chat_id)] = [tuple(place) for place in places]
    for chat_id, alert_time in data["alerts"].items():
        alerts[int(chat_id)] = alert_time


load_data()


def save_city(chat_id, name, lat, lon):
    city = (name, lat, lon)
    cities[chat_id] = city
    saved.setdefault(chat_id, [])
    if city not in saved[chat_id]:
        saved[chat_id].append(city)
    logging.info("Населённый пункт сохранён")
    adding.discard(chat_id)
    save_data()

def remember(message):
    to_delete.setdefault(message.chat.id, []).append(message.message_id)

def clean(chat_id):
    for mid in to_delete.pop(chat_id, []):
        try:
            bot.delete_message(chat_id, mid)
        except Exception:
            logging.warning("Ошибка очистки чата(def clean(chat_id))")


def main_menu():
    markup = telebot.types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.row("Погода сейчас ⛅")
    markup.row("Список городов 🌇", "Добавить новый город ➕")
    markup.row("Включить/выключить утренние оповещения о погоде ⏰")
    return markup


def cancel_button():
    return telebot.types.InlineKeyboardButton("❌ Отмена", callback_data="cancel")


def get_timezone(lat, lon):
    if (lat, lon) not in timezones:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {"latitude": lat, "longitude": lon, "timezone": "auto"}
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        timezones[(lat, lon)] = response.json()["timezone"]
    return timezones[(lat, lon)]


def send_alerts():
    while True:
        for chat_id, alert_time in list(alerts.items()):
            try:
                city_name, lat, lon = cities[chat_id]
                now = datetime.now(ZoneInfo(get_timezone(lat, lon))).strftime("%H:%M")
                if alert_time == now:
                    text = "<b>⏰ Прогноз на день ⏰</b>\n\n" + get_weather(city_name, lat, lon) + " " + day_forecast(lat, lon)
                    bot.send_message(chat_id, text, parse_mode="HTML")
            except Exception:
                logging.exception("Ошибка отправки ежедневного прогноза (функция - send_alerts())")
        sleep(61 - datetime.now().second)


@bot.message_handler(commands=["start"])
def start(message):
    waiting.pop(message.chat.id, None)
    remember(message)
    adding.add(message.chat.id)
    remember(bot.send_message(message.chat.id, "Привет! Я бот, который может рассказать тебе о погоде в твоём населённом пункте и дать советы как одеться. Для начала напиши свой населённый пункт:"))


@bot.message_handler(func=lambda message: message.text == "Добавить новый город ➕")
def add_city(message):
    remember(message)
    waiting.pop(message.chat.id, None)
    adding.add(message.chat.id)
    remember(bot.send_message(message.chat.id, "Введи свой населённый пункт:"))


@bot.message_handler(commands=["weather"])
@bot.message_handler(func=lambda message: message.text == "Погода сейчас ⛅")
def weather(message):
    if message.chat.id not in cities: 
        remember(bot.send_message(message.chat.id, writecitypls))
        return
    city_name, lat, lon = cities[message.chat.id]
    try:
        bot.send_message(message.chat.id, get_weather(city_name, lat, lon))
    except Exception:
        logging.exception("Не удалось отправить погоду")
        bot.send_message(message.chat.id, "Не удалось отправить погоду, попробуй позже.")



@bot.message_handler(func=lambda message: message.text == "Список городов 🌇")
def show_cities(message):
    remember(message)
    chat_id = message.chat.id
    if chat_id not in saved:
        remember(bot.send_message(chat_id, writecitypls))
        return
    markup = telebot.types.InlineKeyboardMarkup()
    for i, city in enumerate(saved[chat_id]):
        button = telebot.types.InlineKeyboardButton(city[0], callback_data=f"city:{i}")
        markup.add(button)
    remember(bot.send_message(chat_id, "Выбери свой населённый пункт:", reply_markup=markup))


@bot.message_handler(func=lambda message: message.text == "Включить/выключить утренние оповещения о погоде ⏰")
def alerts_work(message):
    remember(message)
    if message.chat.id not in cities:
        remember(bot.send_message(message.chat.id, writecitypls))
        return
    if message.chat.id in alerts:
        del alerts[message.chat.id]
        answer = "Оповещения выключены."
    else:
        alerts[message.chat.id] = "07:00"
        answer = "Буду присылать прогноз на день в 07:00"
    save_data()
    clean(message.chat.id)
    bot.send_message(message.chat.id, answer, reply_markup=main_menu())


@bot.message_handler(func=lambda message: True)
def remember_city(message):
    chat_id = message.chat.id
    if chat_id in cities and chat_id not in adding:
        bot.delete_message(chat_id, message.message_id)
        return
    remember(message)
    if message.chat.id in waiting:
        name = waiting[message.chat.id][0]["name"]
        try:
            found = search_place(name, message.text)
        except Exception:
            logging.exception("Сломался поиск города (remember_city)")
            remember(bot.send_message(message.chat.id, "Поиск города не работает, попробуй позже."))
            return
        if len(found) == 0:
            remember(bot.send_message(message.chat.id, "В этой области не нашёл. Напиши область ещё раз:", reply_markup=telebot.types.InlineKeyboardMarkup().add(cancel_button())))
            return
        if len(found) > 1:
            choices[message.chat.id] = found
            del waiting[message.chat.id]
            markup = telebot.types.InlineKeyboardMarkup()
            for i, place in enumerate(found):
                parts = place["display_name"].split(", ")
                district = parts[1]
                for part in parts:
                    if "район" in part or "муниципальный" in part or "кожуун" in part or "городской округ" in part or "улус" in part:
                        district = part
                        break
                button = telebot.types.InlineKeyboardButton(district, callback_data=str(i))
                markup.add(button)
            markup.add(cancel_button())
            remember(bot.send_message(message.chat.id, "Выбери район:", reply_markup=markup))
            return
        city = found[0]
        save_city(message.chat.id, city["name"], city["lat"], city["lon"])
        del waiting[message.chat.id]
        clean(message.chat.id)
        bot.send_message(message.chat.id, foundcity, reply_markup=main_menu())
        return
    try: 
        results = find_city(message.text)
    except Exception:
        logging.exception("Сломался поиск города (remember_city)")
        remember(bot.send_message(message.chat.id, "Поиск города не работает, попробуй позже."))
        return
    if results is None:
        remember(bot.send_message(message.chat.id, "Твой населённый пункт не найден. Попробуй ещё раз или напиши ближайший город:"))
        return
    if len(results) > 1:
        waiting[message.chat.id] = results
        remember(bot.send_message(message.chat.id, "Напиши область, в которой находится твой населённый пункт (например, Краснодарский край):", reply_markup=telebot.types.InlineKeyboardMarkup().add(cancel_button())))
        return
    city = results[0]
    save_city(message.chat.id, city["name"], city["latitude"], city["longitude"])
    clean(message.chat.id)
    bot.send_message(message.chat.id, foundcity, reply_markup=main_menu())


@bot.callback_query_handler(func=lambda call: call.data.startswith("city:"))
def pick_city(call):
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)
    if chat_id not in saved:
        return
    i = int(call.data.split(":")[1])
    name, lat, lon = saved[chat_id][i]
    save_city(chat_id, name, lat, lon)
    clean(chat_id)
    bot.send_message(chat_id, f"Выбран населенный пункт: {name} 📍", reply_markup=main_menu())


@bot.callback_query_handler(func=lambda call: call.data == "cancel")
def cancel(call):
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id)
    waiting.pop(chat_id, None)
    choices.pop(chat_id, None)
    clean(chat_id)
    adding.add(chat_id)
    remember(bot.send_message(chat_id, "Введи свой населённый пункт:"))


@bot.callback_query_handler(func=lambda call: True)
def choose_district(call):
    chat_id = call.message.chat.id
    if chat_id not in choices:
        bot.send_message(chat_id, "Напиши название ещё раз:")
        return
    place = choices[chat_id][int(call.data)]
    save_city(chat_id, place["name"], place["lat"], place["lon"])
    bot.answer_callback_query(call.id)
    del choices[chat_id]
    clean(chat_id)
    bot.send_message(chat_id, foundcity, reply_markup=main_menu())


threading.Thread(target=send_alerts, daemon=True).start()
logging.info("Бот запущен.")
bot.infinity_polling()
logging.info("Бот выключен.")
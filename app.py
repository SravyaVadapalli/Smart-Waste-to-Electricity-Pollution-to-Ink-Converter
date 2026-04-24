from flask import Flask, render_template, jsonify, request
import pandas as pd
import joblib
from datetime import datetime
import boto3

app = Flask(__name__)

# ---------- AWS DynamoDB ----------
dynamodb = boto3.resource("dynamodb", region_name="ap-south-1")
table = dynamodb.Table("SensorData")

# ---------- ML models ----------
alert_model = joblib.load(
    r"C:\Waste_To_Power\waste_alert_model.pkl"
)

power_model = joblib.load(
    r"C:\Waste_To_Power\power_estimator.pkl"
)

KWH_PER_KG = 0.6

def estimate_energy_kwh(waste_g: float) -> float:
    waste_kg = float(waste_g) / 1000.0
    return waste_kg * KWH_PER_KG



# ---------- READ LATEST ROW FROM DYNAMODB ----------
def get_latest_row():
    """
    Get the most recent record from SensorData.
    Lambda stores: id, timestamp (ISO), temperature, humidity, lux, voltage, weight.
    """
    try:
        resp = table.scan()
        items = resp.get("Items", [])
        if not items:
            return None

        # pick item with max timestamp
        latest = max(items, key=lambda x: x["timestamp"])

        return {
            "waste_kg": float(latest["weight"]),
            "temp_c": float(latest["temperature"]),
            "humidity_pct": float(latest["humidity"]),
            "light_intensity": float(latest["lux"]),
            "voltage_v": float(latest["voltage"]),
        }
    except Exception as e:
        print("Cloud read error:", e)
        return None


# ---------- PAGES ----------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/power-estimation")
def power_estimation_page():
    return render_template("power_estimation.html")


# ---------- LIVE DATA API ----------
@app.route("/api/data")
def api_data():
    row = get_latest_row()
    if row is None:
        return jsonify({"error": "No sensor data found in cloud."})

    feature_names = ["waste_kg", "temp_c", "humidity_pct", "light_intensity", "voltage_v"]
    X = pd.DataFrame([[
        row["waste_kg"],
        row["temp_c"],
        row["humidity_pct"],
        row["light_intensity"],
        row["voltage_v"],
    ]], columns=feature_names)

    ml_pred = int(alert_model.predict(X)[0])

    # temp > 32°C => always alert
    temp_alert = row["temp_c"] > 35.0
    final_alert = 1 if (ml_pred == 1 or temp_alert) else 0

    if final_alert:
        alert_level = "ALERT"
        alert_message = (
            "Combustion conditions are unsafe. "
            "Temperature is high or model predicts risk. Please stop the process."
        )
    else:
        alert_level = "SAFE"
        alert_message = "System is operating within safe limits."

    energy_kwh = estimate_energy_kwh(row["waste_kg"])

    # NEW: get latest timestamp from DynamoDB
    latest_ts = None
    try:
        resp = table.scan()
        items = resp.get("Items", [])
        if items:
            latest_item = max(items, key=lambda x: x["timestamp"])
            latest_ts = latest_item["timestamp"]   # e.g. "2026-03-13T18:36:07.123456"
    except Exception as e:
        print("Error fetching latest timestamp:", e)

    payload = {
        "sensors": row,
        "alert_level": alert_level,
        "alert_message": alert_message,
        "energy_kwh": round(energy_kwh, 3),
        "timestamp": latest_ts,   # <-- added for graphs
    }
    return jsonify(payload)



# ---------- MANUAL ALERT TEST ----------
@app.route("/api/manual-test")
def api_manual_test():
    row = get_latest_row()
    if row is None:
        return jsonify({"error": "No sensor data found in cloud."})

    row["temp_c"] = 150.0  # force high temp

    feature_names = ["waste_kg", "temp_c", "humidity_pct", "light_intensity", "voltage_v"]
    X = pd.DataFrame([[
        row["waste_kg"],
        row["temp_c"],
        row["humidity_pct"],
        row["light_intensity"],
        row["voltage_v"],
    ]], columns=feature_names)

    ml_pred = int(alert_model.predict(X)[0])
    temp_alert = row["temp_c"] > 80.0
    final_alert = 1 if (ml_pred == 1 or temp_alert) else 0

    if final_alert:
        alert_level = "ALERT"
        alert_message = "Manual test: high temperature simulated."
    else:
        alert_level = "SAFE"
        alert_message = "Manual test did not trigger an alert."

    energy_kwh = estimate_energy_kwh(row["waste_kg"])

    payload = {
        "sensors": row,
        "alert_level": alert_level,
        "alert_message": alert_message,
        "energy_kwh": round(energy_kwh, 3),
    }
    return jsonify(payload)


# ---------- POWER ESTIMATION API ----------
@app.route("/api/power-estimate", methods=["POST"])
def api_power_estimate():
    data = request.get_json()

    waste_kg = float(data.get("waste_kg", 0))
    avg_temp_c = float(data.get("avg_temp_c", 0))
    avg_humidity = float(data.get("avg_humidity", 0))

    # value coming from select element, e.g. "Dry mixed waste"
    waste_type_str = str(data.get("waste_type", "Dry mixed waste")).strip().lower()

    # map dropdown text → numeric code used in model
    if waste_type_str == "organic / food waste":
        waste_type = 0          # organic
    elif waste_type_str == "plastic waste":
        waste_type = 1          # plastic
    elif waste_type_str == "paper / cardboard":
        waste_type = 2          # paper
    elif waste_type_str == "dry mixed waste":
        waste_type = 3          # dry mixed
    elif waste_type_str == "wet mixed waste":
        waste_type = 4          # wet mixed
    else:
        waste_type = 3          # default dry mixed

    X = pd.DataFrame([{
        "waste_kg": waste_kg,
        "avg_temp_c": avg_temp_c,
        "avg_humidity": avg_humidity,
        "waste_type": waste_type
    }])

    pred_energy = float(power_model.predict(X)[0])
    return jsonify({"estimated_energy_kwh": round(pred_energy, 3)})


# ---------- HISTORY API FROM DYNAMODB ----------
from datetime import datetime

@app.route("/api/history")
def api_history():
    try:
        # 1) Read all items from DynamoDB
        resp = table.scan()
        items = resp.get("Items", [])

        rows = []
        for it in items:
            rows.append({
                "timestamp": it["timestamp"],          # e.g. "2026-03-13T18:36:07.123456"
                "waste_kg": float(it["weight"]),
                "temp_c": float(it["temperature"]),
                "humidity_pct": float(it["humidity"]),
                "light_intensity": float(it["lux"]),
                "voltage_v": float(it["voltage"]),
            })

        # 2) Read filter params from frontend
        start = request.args.get("start")   # "YYYY-MM-DD" or None
        end = request.args.get("end")       # "YYYY-MM-DD" or None
        sensor = request.args.get("sensor", "all")

        # 3) Apply date filters
        filtered = []
        for r in rows:
            ts_raw = r["timestamp"]             # full ISO string
            ts_clean = ts_raw.split(".")[0]     # remove microseconds -> "2026-03-13T18:36:07"
            ts = datetime.fromisoformat(ts_clean)

            if start:
                start_dt = datetime.fromisoformat(start)  # 2026-03-13 00:00:00
                if ts < start_dt:
                    continue

            if end:
                end_dt = datetime.fromisoformat(end).replace(
                    hour=23, minute=59, second=59
                )
                if ts > end_dt:
                    continue

            filtered.append(r)

        # 4) Sort by timestamp
        rows = sorted(filtered, key=lambda x: x["timestamp"])

        # 5) If specific sensor selected, keep only that column + timestamp
        if sensor != "all":
            rows = [{"timestamp": r["timestamp"], sensor: r[sensor]} for r in rows]

        # 6) Limit to last 200 rows for dashboard
        return jsonify({"rows": rows[-200:]})
    except Exception as e:
        print("History error:", e)
        return jsonify({"rows": []})


if __name__ == "__main__":
    app.run(debug=True)

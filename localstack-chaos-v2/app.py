import os
from flask import Flask, jsonify, render_template
import boto3
from prometheus_flask_exporter import PrometheusMetrics
from utils.helpers import load_json, log_event
import monitoring  # module de surveillance

# Initialisation de l'application Flask
app = Flask(__name__)

# Intégration Prometheus : crée automatiquement /metrics
metrics = PrometheusMetrics(app)
metrics.info("flask_app_info", "Application Flask avec LocalStack", version="1.0.0")

# Configuration dynamique de l'URL AWS (LocalStack)
AWS_ENDPOINT = os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566")
AWS_REGION = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
AWS_ACCESS_KEY = os.getenv("AWS_ACCESS_KEY_ID", "test")
AWS_SECRET_KEY = os.getenv("AWS_SECRET_ACCESS_KEY", "test")

# Clients AWS simulés
s3_client = boto3.client(
    "s3",
    endpoint_url=AWS_ENDPOINT,
    region_name=AWS_REGION,
    aws_access_key_id=AWS_ACCESS_KEY,
    aws_secret_access_key=AWS_SECRET_KEY
)

client_ec2 = boto3.client(
    "ec2",
    endpoint_url=AWS_ENDPOINT,
    region_name=AWS_REGION,
    aws_access_key_id=AWS_ACCESS_KEY,
    aws_secret_access_key=AWS_SECRET_KEY
)

# Charger la config des pannes
chaos_config = load_json("chaos_config.json", default={"failures": []})

@app.route("/")
def index():
    """Page principale du dashboard"""
    return render_template("index.html", failures=chaos_config.get("failures", []))

# --- Gestion des Buckets ---
@app.route("/create-bucket/<name>")
def create_bucket(name: str):
    try:
        s3_client.create_bucket(Bucket=name)
        log_event(f"🔄 Bucket {name} créé")
        return jsonify({"message": f"✅ Bucket '{name}' créé avec succès"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/list-buckets")
def list_buckets():
    try:
        response = s3_client.list_buckets()
        buckets = [bucket["Name"] for bucket in response.get("Buckets", [])]
        return jsonify({"buckets": buckets})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# --- Gestion des Instances EC2 ---
@app.route("/list-instances")
def list_instances():
    """Lister les instances EC2 avec leur état"""
    try:
        resp = client_ec2.describe_instances()
        vms = [
            {"id": i["InstanceId"], "state": i["State"]["Name"]}
            for r in resp["Reservations"] for i in r["Instances"]
        ]
        return jsonify({"instances": vms})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/kill-instance")
def kill_instance():
    """Arrêter une instance EC2 au hasard"""
    resp = client_ec2.describe_instances()
    all_instances = [i["InstanceId"] for r in resp["Reservations"] for i in r["Instances"]]
    if not all_instances:
        return jsonify({"error": "Aucune instance active"}), 404
    vm = all_instances[0]
    client_ec2.terminate_instances(InstanceIds=[vm])
    log_event(f"💥 Instance {vm} arrêtée")
    return jsonify({"message": f"💥 Instance {vm} arrêtée"})

# --- Injection de pannes ---
@app.route("/inject/<failure_id>")
def inject_failure(failure_id):
    failures = chaos_config.get("failures", [])
    failure = next((f for f in failures if f["id"] == failure_id), None)
    if not failure:
        return jsonify({"status": "error", "message": f"Panne {failure_id} inconnue"}), 404
    log_event(f"💥 Panne injectée : {failure['description']}")
    return jsonify({"status": "success", "message": f"Panne {failure['description']} déclenchée"})

# --- Monitoring ---
@app.route("/monitor")
def monitor():
    try:
        monitoring.monitor_all()
        return jsonify({"status": "success", "message": "Monitoring effectué, voir logs"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})

# --- Logs ---
@app.route("/logs")
def logs():
    log_path = "logs/events.log"
    if not os.path.exists(log_path):
        return jsonify({"status": "empty", "logs": []})
    with open(log_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    return jsonify({"status": "success", "logs": [line.strip() for line in lines[-50:]]})

# --- Interface Web ---
@app.route("/ui")
def ui():
    return render_template("index.html", failures=chaos_config.get("failures", []))

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
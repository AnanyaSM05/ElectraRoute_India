from flask import Flask, jsonify, render_template
import folium
import requests
import time

app = Flask(__name__)

# --- TomTom & Weather API Keys ---
TOMTOM_API_KEY = "csbEkRT6qBhgpBbF18Rfb7OiUxaf3fwh"
WEATHER_API_KEY = "27642821ec6e489baa3153041252605"

# --- Route Data ---
routes = [
    {"name": "Coimbatore to Salem", "start": "11.0168,76.9558", "end": "11.6643,78.1460", "base": 430},
    {"name": "Navi Mumbai to Pune", "start": "19.0368,73.0158", "end": "18.5196,73.8554", "base": 560},
    {"name": "Hubli to Chitradurga", "start": "15.36,75.12", "end": "14.23,76.40", "base": 320},
    {"name": "Surat to Vadodara", "start": "21.1702,72.8311", "end": "22.3072,73.1812", "base": 500},
    {"name": "Mumbai to Nashik", "start": "19.0760,72.8777", "end": "19.9975,73.7898", "base": 390},
    {"name": "Chennai to Bengaluru", "start": "13.0475255,80.2086732", "end": "12.9539974,77.6309395"},
    {"name": "Ambala to Jalandhar", "start": "29.745, 76.9726", "end": "31.3260, 75.5762"},
    {"name": "Paradeep to Barbil", "start" : "20.3183662514296, 86.6088025458791", "end": "22.102196649328008, 85.37084792490344"}
]

# --- Utility Functions ---
def get_midpoint(start, end):
    lat1, lon1 = map(float, start.split(","))
    lat2, lon2 = map(float, end.split(","))
    return round((lat1 + lat2) / 2, 4), round((lon1 + lon2) / 2, 4)

def fetch_weather(lat, lon):
    url = f"http://api.weatherapi.com/v1/current.json?key={WEATHER_API_KEY}&q={lat},{lon}"
    try:
        response = requests.get(url)
        data = response.json()
        return {
            "text": data["current"]["condition"]["text"],
            "icon": data["current"]["condition"]["icon"],
            "temp_c": data["current"]["temp_c"]
        }
    except Exception as e:
        print(f"Weather fetch error at {lat},{lon}: {e}")
        return None

def fetch_live_truck_estimate(route):
    route_url = (
        f"https://api.tomtom.com/routing/1/calculateRoute/{route['start']}:{route['end']}/json"
        f"?key={TOMTOM_API_KEY}"
        f"&traffic=true"
        f"&vehicleEngineType=combustion"
        f"&vehicleCommercial=true"
        f"&vehicleMaxSpeed=80"
        f"&vehicleWeight=10000"
        f"&vehicleAxleWeight=5000"
    )
    try:
        response = requests.get(route_url)
        data = response.json()
        summary = data["routes"][0]["summary"]
        travel = summary["travelTimeInSeconds"]
        free = summary["noTrafficTravelTimeInSeconds"]
        ratio = travel / free if free != 0 else 1.0
        est = int(route["base"] * ratio)
        return est
    except Exception as e:
        print(f"Error getting traffic data for {route['name']}: {e}")
        return route["base"]

@app.route('/api/live_truck_data')
def live_truck_data():
    timestamp = time.strftime('%H:%M:%S')
    trend_data = []
    for route in routes:
        est = fetch_live_truck_estimate(route)
        trend_data.append({
            'route': route['name'],
            'count': est,
            'time': timestamp
        })
    return jsonify(trend_data)



@app.route('/')
def index():
    m = folium.Map(location=[11.3, 77.2], zoom_start=6)
    route_layer = folium.FeatureGroup(name='Routes', show=True)
    live_estimations = {}
    route_summaries = []

    # --- Feature Groups ---
    substation_layer = folium.FeatureGroup(name='Substations', show=False)
    renewable_layer = folium.FeatureGroup(name='Renewables', show=False)
    charging_layer = folium.FeatureGroup(name='Charging Stations', show=False)
    industry_layer = folium.FeatureGroup(name='Industries', show=False)
    route_layer = folium.FeatureGroup(name='Routes', show=True)

    for route in routes:
        start, end = route['start'], route['end']
        route_url = (
            f"https://api.tomtom.com/routing/1/calculateRoute/{start}:{end}/json"
            f"?key={TOMTOM_API_KEY}&traffic=true"
            f"&vehicleEngineType=combustion"
            f"&vehicleCommercial=true"
            f"&vehicleMaxSpeed=80"
            f"&vehicleWeight=10000"
            f"&vehicleAxleWeight=5000"
        )
        try:
            response = requests.get(route_url)
            data = response.json()
            summary = data["routes"][0]["summary"]
            route_coords = data['routes'][0]['legs'][0]['points']
            truck_route = [(pt['latitude'], pt['longitude']) for pt in route_coords]
            sampled_points = truck_route[::25]

            route_summaries.append({
                "name": route["name"],
                "distance_km": round(summary["lengthInMeters"] / 1000, 2),
                "travel_time_min": round(summary["travelTimeInSeconds"] / 60, 1)
            })

            total_estimated_trucks = 0
            base_trucks_per_segment = 20

            for lat, lon in sampled_points:
                traffic_url = (
                    f"https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json"
                    f"?point={lat},{lon}&unit=KMPH&key={TOMTOM_API_KEY}"
                )
                traffic_resp = requests.get(traffic_url)
                if traffic_resp.status_code == 200:
                    traffic_data = traffic_resp.json()
                    fsd = traffic_data.get('flowSegmentData', {})
                    current_speed = fsd.get('currentSpeed', 0)
                    free_flow_speed = fsd.get('freeFlowSpeed', 0)

                    if current_speed > 0 and free_flow_speed > 0:
                        traffic_factor = free_flow_speed / current_speed
                        estimated_trucks = base_trucks_per_segment * traffic_factor
                        total_estimated_trucks += estimated_trucks

                        popup_text = (
                            f"Estimated Trucks: {int(estimated_trucks)}<br>"
                            f"Current Speed: {current_speed} km/h<br>"
                            f"Free Flow Speed: {free_flow_speed} km/h"
                        )
                        folium.CircleMarker(
                            location=[lat, lon],
                            radius=7,
                            color='red',
                            fill=True,
                            fill_color='red',
                            fill_opacity=0.7,
                            popup=popup_text
                        ).add_to(route_layer)
                    else:
                        folium.CircleMarker(
                            location=[lat, lon],
                            radius=5,
                            color='gray',
                            fill=True,
                            fill_color='gray',
                            fill_opacity=0.5,
                            popup="Traffic data unavailable"
                        ).add_to(route_layer)
                else:
                    folium.CircleMarker(
                        location=[lat, lon],
                        radius=5,
                        color='gray',
                        fill=True,
                        fill_color='gray',
                        fill_opacity=0.5,
                        popup="Traffic data request failed"
                    ).add_to(route_layer)

            live_estimations[route["name"]] = int(total_estimated_trucks)

            folium.PolyLine(
                truck_route,
                color='red',
                weight=3,
                tooltip=f"{route['name']} ({int(total_estimated_trucks)} trucks)"
            ).add_to(route_layer)

        except Exception as e:
            print(f"Error processing route {route['name']}: {e}")
            live_estimations[route["name"]] = route.get("base", 400)
            route_summaries.append({
                "name": route["name"],
                "distance_km": "N/A",
                "travel_time_min": "N/A"
            })

        time.sleep(0.2)


    # Substations
    substations = [
        # COIMBATORE TO SALEM
        {"route": "Coimbatore to Salem","name": "Arasur AIS", "lat": 11.1269, "lon": 77.1929, "voltage": "400/220 kV"},
        {"route": "Coimbatore to Salem","name": "K. Paramathi", "lat": 11.0398, "lon": 77.7583, "voltage": "110/33 kV"},
        {"route": "Coimbatore to Salem","name": "Salem AIS", "lat": 11.6643, "lon": 78.1460, "voltage": "400/220 kV"},
        {"route": "Coimbatore to Salem","name": "Pugalur HVDC", "lat": 10.9500, "lon": 77.9500, "voltage": "HVDC"},
        {"route": "Coimbatore to Salem","name": "Dharmapuri AIS", "lat": 11.7600, "lon": 78.1600, "voltage": "400/220 kV"},
        {"route": "Coimbatore to Salem","name": "Periyakodivery", "lat": 11.5000, "lon": 77.8000, "voltage": "110/33 kV"},
        {"route": "Coimbatore to Salem","name": "Nagapattinam(PGCIL)", "lat": 10.961668, "lon": 77.3126364, "voltage": "400/220 kV"},

        # NAVI MUMBAI TO PUNE
        {"route": "Navi Mumbai to Pune","name": "Kalamboli MSEB Substation", "lat": 19.0007, "lon": 73.1232, "voltage": "400/220 kV"},
        {"route": "Navi Mumbai to Pune","name": "Khopoli MIDC Grid Area", "lat": 18.7639, "lon": 73.3406, "voltage": "110/33 kV"},
        {"route": "Navi Mumbai to Pune","name": "Talegaon Industrial Substation", "lat": 18.7380, "lon": 73.6820, "voltage": "400/220 kV"},
        {"route": "Navi Mumbai to Pune","name": "Chakan MIDC Power Grid", "lat": 18.7550, "lon": 73.8470, "voltage": "400/220 kV"},
        {"route": "Navi Mumbai to Pune","name": "Pimpri Chinchwad MSEDCL Substation", "lat": 18.6257, "lon": 73.8149, "voltage": "400/220 kV"},
        
        #Hubli to Chitradurga
        {"route": "Hubli to Chitradurga","name": " Ramakoppa Substation", "lat": 15.1631,  "lon": 75.1447, "voltage": "400/220 kV"},
        {"route": "Hubli to Chitradurga","name": " Angodu Substation", "lat": 14.3919,  "lon": 76.0674, "voltage": "400/220 kV"},
        {"route": "Hubli to Chitradurga","name": " KEB Grid Renebrnnur Substation", "lat": 14.6103,  "lon": 75.6243, "voltage": "400/220 kV"},
        {"route": "Hubli to Chitradurga","name": "KEB Power Haveri Substation", "lat": 14.8009,  "lon": 75.3903, "voltage": "400/220 kV"},
        {"route": "Hubli to Chitradurga","name": "Vestas wind technology Gonur  Substation", "lat": 14.2654,  "lon": 76.3355, "voltage": "400/220 kV"},
        
        #surat to vadodara
        {"route": "Surat to Vadodara","name": "Palsana GETCO Substation", "lat": 21.2085, "lon": 72.9282, "voltage": "220kV"},
        {"route": "Surat to Vadodara","name": "Vav GETCO Substation (Bharuch)", "lat": 21.6952, "lon": 73.0562, "voltage": "220kV"},
        
        #Mumbai to Nashik
         {"route": "Mumbai to Nashik","name": "Ghoti Budruk", "lat": 19.7050, "lon": 73.6240, "voltage": "132 kV"},
         {"route": "Mumbai to Nashik","name": "Igatpuri", "lat": 19.6960, "lon": 73.5610, "voltage": "220 kV"},
         {"route": "Mumbai to Nashik","name": "Shahapur Outskirts", "lat": 19.4650, "lon": 73.3350, "voltage": "132 kV"},

         #Chennai to Bengaluru
        {"route": "Chennai to Bengaluru","name": "33KV GREAMS ROAD SUBSTATION","lat": 13.0581,"lon": 80.2543,"voltage": "33KV"},
        {"route": "Chennai to Bengaluru","name": "HCL 110/33KV Sub Station","lat": 12.9061,"lon": 80.2152,"voltage": "110/33KV"},
        {"route": "Chennai to Bengaluru","name": "230/33kV RA Puram Substation","lat": 13.0218,"lon": 80.2536,"voltage": "230/33kV"},
        {"route": "Chennai to Bengaluru","name": "Mathur 110/33KV Substation","lat": 13.1742,"lon": 80.24732,"voltage": "110/33KV"},

         #Ambala to Jalandhar
        {"route": "Ambala to Jalandhar","name":"Dera Bassi (Golden Hut)","lat":30.5445,"lon":76.8215,"voltage":"150KV/350KV"}, 
        {"route": "Ambala to Jalandhar","name":"Kurukshetra (Hotel Golden Hut)","lat":29.9459,"lon":76.8994,"voltage":"33KV "},
        {"route": "Ambala to Jalandhar","name":"Uchana (Tourism Resort)","lat":29.745,"lon":76.9726,"voltage":"33KV"},

        #Paradeep to Barbil
        {"route": "Paradeep to Barbil","name": "Power Grid Corporation of India Limited", "lat":20.313, "lon":85.8418, "voltage":"220/400/765kv"},
        {"route": "Paradeep to Barbil","name": "BARI-RAMACHANDRAPUR Power Grid", "lat":20.7517, "lon":86.3295, "voltage":"220/400kv"},
        {"route": "Paradeep to Barbil","name": "Power grid", "lat":20.8608, "lon":86.3365, "voltage":"220/400kv"},
        {"route": "Paradeep to Barbil","name": "132/33 KV GRID S/S. OPTCL", "lat":21.2295, "lon":86.1235, "voltage":"33/132kv"},
        {"route": "Paradeep to Barbil","name": "Powergrid Corporation of India", "lat":21.6693, "lon":85.6507, "voltage":"220/400kv"}
        
    ]
    for s in substations:
        folium.Marker([s["lat"], s["lon"]],
                      popup=f"{s['name']} ({s['voltage']})",
                      icon=folium.Icon(color='blue', icon='bolt', prefix='fa')).add_to(substation_layer)

    # Renewables
    renewables = [
        # COIMBATORE TO SALEM
        {"route": "Coimbatore to Salem","name": "Kayathar Wind Farm Zone", "lat": 10.957, "lon": 77.341, "type": "Wind"},
        {"route": "Coimbatore to Salem","name": "Sankarankoil Solar Park", "lat": 10.957, "lon": 77.892, "type": "Solar"},
        {"route": "Coimbatore to Salem","name": "ARS Solar Power Plant", "lat": 11.2645, "lon": 77.0547, "type": "Solar"},
        {"route": "Coimbatore to Salem","name": "M/S.JLV WIND POWER", "lat": 10.8088, "lon": 77.2028, "type": "Wind"},
        {"route": "Coimbatore to Salem","name": "Zf Wind Power Coimbatore Private Limited", "lat": 11.1317, "lon": 77.1785, "type": "Wind"},
        {"route": "Coimbatore to Salem","name": "SWELECT HHV Solar Photovoltaics Pvt. Ltd.", "lat": 11.1430, "lon":  77.0050, "type": "Solar"},
        {"route": "Coimbatore to Salem","name": "VC Green Energy", "lat": 10.875476, "lon": 77.1620733, "type": "Solar"},

        # NAVI MUMBAI TO PUNE
        {"route": "Navi Mumbai to Pune","name": "Hinjawadi IT Solar Rooftops", "lat": 18.5941, "lon": 73.7093, "type": "Solar"},
        {"route": "Navi Mumbai to Pune","name": "Talegaon Solar Industrial ", "lat": 18.7378, "lon": 73.6799, "type": "Solar"},
        {"route": "Navi Mumbai to Pune","name": "Panvel MIDC Solar Zone", "lat": 18.9939, "lon": 73.1101, "type": "Solar"},
        {"route": "Navi Mumbai to Pune","name": "Pune Airport Solar Plant", "lat": 18.5822, "lon": 73.9197, "type": "Solar"},
        {"route": "Navi Mumbai to Pune","name": "Khopoli Wind Farm", "lat": 18.7600, "lon": 73.3400, "type": "Wind"},
        {"route": "Navi Mumbai to Pune","name": "Khalapur Wind Farm", "lat": 18.8000, "lon": 73.2900, "type": "Wind"},
        {"route": "Navi Mumbai to Pune","name": "Lonavala Ridge Wind Farm", "lat": 18.7483, "lon": 73.4051, "type": "Wind"},
        {"route": "Navi Mumbai to Pune","name": "Rajmachi Hill Wind Corridor", "lat": 18.7350, "lon": 73.4050, "type": "Wind"},
        {"route": "Navi Mumbai to Pune","name": "Khandala Hill Wind Zone", "lat": 18.7686, "lon": 73.3756, "type": "Wind"},
        {"route": "Navi Mumbai to Pune","name": "Chalkewadi Windmill Farms", "lat": 17.4788, "lon": 73.8365, "type": "Wind"},
        
        #Hubli to Chitradurga 
        {"route": "Hubli to Chitradurga","name": " Mayakonda ", "lat":14.321773,  "lon": 76.111559, "type": "Solar"},
        {"route": "Hubli to Chitradurga","name": "Unnamed Solar station", "lat": 14.341453, "lon": 76.398584, "type": "Solar"},
        
        #surat to vadodara
        {"route": "Surat to Vadodara","name": "NTPC Kawas Solar & Gas Plant", "lat": 21.0905, "lon": 72.7118, "type": "Solar + Gas"},
        {"route": "Surat to Vadodara","name": "Vahelam Solar Park", "lat": 21.7941, "lon": 73.2175, "type": "Solar"},
        
        #Mumbai to Nashik
        {"route": "Mumbai to Nashik","name": "Mumbai (Solar project IX)", "lat": 19.1650, "lon":72.9212, "type":"Solar"},
        {"route": "Mumbai to Nashik","name": "Igatpuri Taluka Solar Project", "lat": 19.7878, "lon":73.6599, "type":"Solar"},
        {"route": "Mumbai to Nashik","name": "Nashik Taluka Solar Project", "lat": 19.9937, "lon":73.7221, "type":"Solar"},

        #Chennai to Bengaluru
        {"route": "Chennai to Bengaluru","name": "INDOWIND ENERGY LTD", "lat": 80.2484, "lon":13.0590, "type":"Wind"}, 
        {"route": "Chennai to Bengaluru","name": "First Solar Power India Private Limited", "lat": 79.9650, "lon":12.9573, "type":"Solar"}, 
        {"route": "Chennai to Bengaluru","name": "RAMA SOLAR POWER PLANT 1MW", "lat": 78.5646, "lon":13.1748, "type":"Solar"}, 
        {"route": "Chennai to Bengaluru","name": "Hindupur Solar Park Pvt Ltd(40MW)", "lat": 78.6694, "lon":13.3254, "type":"Solar"},
        {"route": "Chennai to Bengaluru", "name": "UNIQUE SOLAR SYSTEM", "lat": 77.8224, "lon":12.7377, "type":"Solar"},
        {"route": "Chennai to Bengaluru", "name": "Dayanidhi Solar Power Pvt Ltd", "lat": 78.3836, "lon":12.8731, "type":"Solar"},

        #Ambala to Jalandhar
        {"route": "Ambala to Jalandhar","name": "Dera Bassi Solar Site", "lat":30.5430, "lon":76.8225, "type":"Solar"},
        {"route": "Ambala to Jalandhar","name": "Kurukshetra Solar Site", "lat":29.9590, "lon":76.8786, "type":"Solar"},
        {"route": "Ambala to Jalandhar","name": "Uchana Solar Site", "lat":29.467, "lon":76.178, "type":"Solar"},

        #Paradeep to Barbil
        {"route": "Paradeep to Barbil","name": "Power Grid Corporation of India Limited", "lat":20.313, "lon":85.8418, "type":"Grid"},
        {"route": "Paradeep to Barbil","name": "BARI-RAMACHANDRAPUR Power Grid", "lat":20.7517, "lon":86.3295, "type":"Grid"},
        {"route": "Paradeep to Barbil","name": "Power grid", "lat":20.8608, "lon":86.3365, "type":"Grid"},
        {"route": "Paradeep to Barbil","name": "132/33 KV GRID S/S. OPTCL", "lat":21.2295, "lon":86.1235, "type":"Grid"},
        {"route": "Paradeep to Barbil","name": "Powergrid Corporation of India", "lat":21.6693, "lon":85.6507, "type":"Grid"}


    ]
    for r in renewables:
        icon_color = 'orange' if r["type"] == "Solar" else 'purple'
        folium.Marker([r["lat"], r["lon"]],
                      popup=f"{r['name']} ({r['type']})",
                      icon=folium.Icon(color=icon_color, icon='sun' if r["type"] == "Solar" else 'leaf', prefix='fa')).add_to(renewable_layer)

    # Charging Stations
    charging_sites = [
        # COIMBATORE TO SALEM
        {"route": "Coimbatore to Salem","name": "Arasur - Near Industrial Belt", "lat": 11.1269, "lon": 77.1929, "reason": "400kV substation + industrial zone", "distance_km": 0.0},
        {"route": "Coimbatore to Salem","name": "Tiruppur Region", "lat": 11.1075, "lon": 77.3411, "reason": "Textile hub, heavy truck traffic", "distance_km": 0.0},
        {"route": "Coimbatore to Salem","name": "Erode Bypass - Periyakodivery", "lat": 11.5000, "lon": 77.8000, "reason": "Central point, grid availability", "distance_km": 0.0},
        {"route": "Coimbatore to Salem","name": "Salem Entry (Salem AIS)", "lat": 11.6643, "lon": 78.1460, "reason": "City entry, logistics hub", "distance_km": 0.0},
        {"route": "Coimbatore to Salem","name": "Pugalur (Multi-grid Area)", "lat": 10.95, "lon": 77.95, "reason": "400kV AIS/GIS/HVDC grid cluster", "distance_km": 13.2},
        {"route": "Coimbatore to Salem","name": "Salem Steel Plant", "lat": 11.6490, "lon": 78.1830, "reason": "Heavy industrial activity", "distance_km": 4.07},
        {"route": "Coimbatore to Salem","name": "SWELECT HHV Solar station", "lat": 11.1520, "lon": 77.0140, "reason": "Reputed solar manufacturing", "distance_km": 6.84},
        {"route": "Coimbatore to Salem","name": "VC Green Energy", "lat": 11.0337, "lon": 76.9070, "reason": "Solar-powered site ", "distance_km": 6.38},

        # NAVI MUMBAI TO PUNE
        {"route": "Navi Mumbai to Pune","name": "Kune Hill Charging Deck", "lat": 18.7730, "lon": 73.3885, "reason": " infrastructure", "distance_km": 5.0},
        {"route": "Navi Mumbai to Pune","name": "Somatane Toll EV Plaza", "lat": 18.7278, "lon": 73.6882, "reason": " Renewable potential", "distance_km": 4.0},
        {"route": "Navi Mumbai to Pune","name": "Shedung Highway EV Hub", "lat": 18.9992, "lon": 73.1767, "reason": " infrastructure", "distance_km": 6.5},
        
        #Hubli to Chitradurga 
        {"route": "Hubli to Chitradurga","name": "Anagodu", "lat": 14.391918, "lon": 76.067372 , "reason": "Solar-powered site ", "distance_km": 1.7},
        {"route": "Hubli to Chitradurga","name": "Varur", "lat": 15.2159,  "lon": 75.1479 , "reason": "VRL logistics is nearer  ", "distance_km": 1.2},
        {"route": "Hubli to Chitradurga","name": "Kamadod", "lat": 14.5700,  "lon": 75.6902 , "reason": "Industrial area", "distance_km": 1.5},
        {"route": "Hubli to Chitradurga","name": "Haveri ", "lat": 14.8392,  "lon": 75.3547 , "reason": "Beside High way", "distance_km": 0.2},
        {"route": "Hubli to Chitradurga","name": "Chitradurga ", "lat": 14.2654, "lon": 76.3355 , "reason": "Beside highway ", "distance_km": 0.7},
        
        #surat to vadodara
        {"route": "Surat to Vadodara","name": "Palsana Charging Station", "lat": 21.1848, "lon": 72.9196, "reason": "Close to NH-48, near Palsana GIDC", "distance_km": 2.5},
        {"route": "Surat to Vadodara","name": "Bharuch Charging Station", "lat": 21.6945, "lon": 72.9985, "reason": "Strategic midpoint on NH-48", "distance_km": 6.5},
        
        #Mumbai to Nashik
        {"route": "Mumbai to Nashik","name": "Gonde Industrial Area","lat":19.9130, "lon": 73.7010, "reason": "Industrial Zone", "distance_km": 0.9},
        {"route": "Mumbai to Nashik","name": "Kasara Entry Point","lat":19.6480, "lon": 73.5480, "reason": "supportive resting point", "distance_km": 0.9},
        {"route": "Mumbai to Nashik","name": "Khadavli Bridge","lat":19.4250, "lon": 73.3000, "reason": "Beside high way", "distance_km": 1.0},

        #Chennai to Bengaluru
        {"route": "Chennai to Bengaluru","name": "World Trade Center Sales Office","lat": 12.959875,"lon": 80.244653,"reason": "Commercial hub with contact: 1800 102 0115",
        "distance_km":15},
        {"route": "Chennai to Bengaluru","name": "Empty Land (Yelahanka)","lat": 13.0939404,"lon": 77.5923877,"reason": "Near ESIC Branch Office (Contact: 080 2846 0595)","distance_km": 0.0},
        {"route": "Chennai to Bengaluru","name": "Palamaner Industrial Park Area","lat": 13.2049685,"lon": 78.7302713,"reason": "Industrial zone with nearby","distance_km": 8.0},

        #Ambala to Jalandhar
        {"route": "Ambala to Jalandhar","name": "Dera Bassi (Golden Hut)","lat":30.5445,"lon":76.8215, "reason": "Solar site", "distance_km": 0.23},
        {"route": "Ambala to Jalandhar","name": "Kurukshetra (Hotel Golden Hut)","lat":29.9459,"lon":76.8994, "reason": "Solar site", "distance_km": 0.19},
        {"route": "Ambala to Jalandhar","name": "Uchana (Tourism Resort)","lat":29.745,"lon":76.9726, "reason": "Solar site", "distance_km": 0.26},

        #Paradeep to Barbil
        {"route": "PAradeep to Barbil","name": "Bhubaneswar","lat":20.3200,"lon":85.8373,"reason": "Commercial area with all facilities ","distance_km":0.875},
        {"route": "PAradeep to Barbil","name": "Badasuar","lat":20.7670,"lon":86.3466,"reason": "Commercial area","distance_km":2.46},
        {"route": "PAradeep to Barbil","name": "Jalahari","lat":20.8846,"lon":86.3613,"reason": "Empty land","distance_km":3.6},
        {"route": "PAradeep to Barbil","name": "Birbil","lat":21.2465,"lon":86.1355,"reason": "Empty land","distance_km":2.03},
        {"route": "PAradeep to Barbil","name": "Gumura","lat":21.6686,"lon":85.6523,"reason": "Near to Grid","distance_km":200}

    ]
    for c in charging_sites:
        distance_info = f"Distance from route: {c.get('distance_km')} km" if "distance_km" in c else ""
        popup_text = f"{c['name']}<br>{c['reason']}<br>{distance_info}"
        folium.Marker(
            [c["lat"], c["lon"]],
            popup=popup_text,
            icon=folium.Icon(color='green', icon='charging-station', prefix='fa')
        ).add_to(charging_layer)

    # Industries
    industries = [
        # COIMBATORE TO SALEM
        {"route": "Coimbatore to Salem","name": "IndoSpace Coimbatore", "lat": 10.905, "lon": 77.090},
        {"route": "Coimbatore to Salem","name": "Tiruppur Textile Cluster", "lat": 11.1075, "lon": 77.3411},
        {"route": "Coimbatore to Salem","name": "Perumanallur Industrial Park", "lat": 11.152, "lon": 77.397},
        {"route": "Coimbatore to Salem","name": "SIDCO Veerapandi, Salem", "lat": 11.635, "lon": 78.070},
        {"route": "Coimbatore to Salem","name": "Salem Steel Plant", "lat": 11.640, "lon": 78.174},
        {"route": "Coimbatore to Salem","name": "Mettur Industrial Area", "lat": 11.786, "lon": 77.800},
        {"route": "Coimbatore to Salem","name": "Sangagiri Transport Hub", "lat": 11.478, "lon": 77.872},

        #surat to vadodara
        {"route": "surat to vadodara","name": "Palsana GIDC", "lat": 21.1900, "lon": 72.9240},
        {"route": "surat to vadodara","name": "Ankleshwar GIDC", "lat": 21.6214, "lon": 73.0196},
        {"route": "surat to vadodara","name": "Nandesari GIDC", "lat": 22.3798, "lon": 73.1026}
    ]
    for ind in industries:
        folium.Marker([ind["lat"], ind["lon"]],
                      popup=ind["name"],
                      icon=folium.Icon(color='red', icon='industry', prefix='fa')).add_to(industry_layer)


    # Add all layers to map
    route_layer.add_to(m)
    substation_layer.add_to(m)
    renewable_layer.add_to(m)
    charging_layer.add_to(m)
    industry_layer.add_to(m)

    folium.LayerControl(collapsed=False).add_to(m)



    etruck_info = {
        "title": "About Electric Trucks",
        "summary": (
            "Electric trucks (e-trucks) are commercial vehicles powered by electric motors and batteries instead of diesel engines. "
            "They offer zero tailpipe emissions, lower noise, and reduced operating costs. "
            "Modern e-trucks can cover 100–500 km per charge, support fast charging, and are ideal for urban and regional logistics. "
            "Adoption is growing rapidly due to environmental benefits and improved technology, though challenges remain with charging infrastructure and initial costs."
        ),
        "features": [
            "Zero tailpipe emissions, reducing air pollution and greenhouse gases.",
            "Lower operating and maintenance costs due to fewer moving parts.",
            "Smooth, quiet operation—ideal for urban and regional deliveries.",
            "Range: 70–560 km per charge, depending on model and battery size.",
            "Fast charging: 90–120 minutes for a full charge with high-power DC chargers."
        ]
    }



    return render_template(
        'index.html',
        map=m._repr_html_(),
        charging=charging_sites,
        substations=substations,
        renewables=renewables,
        industries=industries,
        etruck_info=etruck_info,
        routes=routes,
        live_estimations=live_estimations,
        route_summaries=route_summaries
    )

if __name__ == '__main__':
    app.run(debug=True)

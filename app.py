from flask import Flask, render_template, request, jsonify, redirect, url_for
import json
import os
import requests
import random
import time
import string
import csv

app = Flask(__name__)

# Konfigurasi Path file database
DATA_JSON = "/root/parsed_videos.json"
RAW_JSON = "/root/scraped_videos_output.json"

def load_videos():
    if os.path.exists(DATA_JSON):
        try:
            with open(DATA_JSON, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def get_categories():
    videos = load_videos()
    cats = sorted(list(set(v.get("category", "Lainnya") for v in videos)))
    return cats

# Fungsi scraper API live untuk sinkronisasi video baru
def live_sync_scraper():
    promotion_code = "zlEpxA"
    api_host = "https://api.yngszcfw.com"
    
    # Registrasi akun baru
    millis = str(int(time.time() * 1000))
    random_digits = "".join(random.choices(string.digits, k=7))
    random_letters = "".join(random.choices(string.ascii_letters, k=15))
    device_sign = f"{millis}{random_digits}{random_letters}"
    
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1"
    }
    
    try:
        r = requests.post(f"{api_host}/api/user/account", json={
            "device_sign": device_sign,
            "device": "h5",
            "promotion_code": promotion_code
        }, headers=headers, timeout=15)
        res_json = r.json()
        if res_json.get("code") != 1:
            return False, "Registrasi API gagal"
        token = res_json["data"]["userinfo"]["membertoken"]
    except Exception as e:
        return False, f"Koneksi API Gagal: {str(e)}"
        
    headers["token"] = token
    
    # Ambil kategori
    try:
        r = requests.post(f"{api_host}/api/index/config", headers=headers, timeout=15)
        res_json = r.json()
        if res_json.get("code") == 1:
            categories = res_json["data"].get("category", [])
        else:
            return False, "Gagal mengambil konfigurasi kategori"
    except Exception as e:
        return False, f"Gagal fetch config: {str(e)}"
        
    all_scraped_videos = {}
    new_index_url = f"{api_host}/api/index/new_index"
    
    # Scrape 13 kategori lengkap
    for c in categories:
        cat_id = c.get('id')
        cat_name = c.get('name')
        
        try:
            r = requests.post(new_index_url, json={
                "category_id": cat_id,
                "list_rows": 30, # Ambil lebih banyak video
                "page": 1,
                "limit": 30
            }, headers=headers, timeout=15)
            res_json = r.json()
            if res_json.get("code") == 1:
                video_data = res_json["data"]
                video_list = []
                if isinstance(video_data, dict):
                    for key in ["list", "video_list", "data"]:
                        if key in video_data and isinstance(video_data[key], list):
                            video_list = video_data[key]
                            break
                    if not video_list:
                        for k, v in video_data.items():
                            if isinstance(v, list) and len(v) > 0:
                                video_list = v
                                break
                elif isinstance(video_data, list):
                    video_list = video_data
                
                all_scraped_videos[f"{cat_id}_{cat_name}"] = video_list
        except Exception:
            pass
            
    # Simpan raw
    with open(RAW_JSON, "w", encoding="utf-8") as f:
        json.dump(all_scraped_videos, f, ensure_ascii=False, indent=2)
        
    # Urai ke parsed
    flat_list = []
    for cat_key, subcategories in all_scraped_videos.items():
        parts = cat_key.split("_", 1)
        category_name = parts[1] if len(parts) > 1 else cat_key
        
        for sub in subcategories:
            subcat_name = sub.get("name", "Tanpa Subkategori")
            resources = sub.get("resource", [])
            if not isinstance(resources, list):
                continue
            for res in resources:
                video_name = res.get("name", "Tanpa Judul")
                cover_image = res.get("image", "")
                duration = res.get("total_time_text", "00:00")
                views = res.get("view", 0)
                likes = res.get("like", 0)
                
                paths = res.get("path", [])
                m3u8_url = ""
                mp4_url = ""
                if paths and isinstance(paths, list):
                    path_item = paths[0]
                    m3u8_url = path_item.get("path", "")
                    mp4_url = path_item.get("down_path", "")
                
                flat_list.append({
                    "category": category_name,
                    "subcategory": subcat_name,
                    "title": video_name,
                    "m3u8_url": m3u8_url,
                    "mp4_url": mp4_url,
                    "cover_image": cover_image,
                    "duration": duration,
                    "views": views,
                    "likes": likes
                })
                
    with open(DATA_JSON, "w", encoding="utf-8") as f:
        json.dump(flat_list, f, ensure_ascii=False, indent=2)
        
    return True, len(flat_list)

@app.route('/')
def index():
    videos = load_videos()
    categories = get_categories()
    
    # Filter kategori
    selected_cat = request.args.get('category', '')
    if selected_cat:
        videos = [v for v in videos if v.get('category') == selected_cat]
        
    # Fitur Pencarian
    search_query = request.args.get('search', '').lower()
    if search_query:
        videos = [v for v in videos if search_query in v.get('title', '').lower() or search_query in v.get('subcategory', '').lower()]
        
    # Pagination
    try:
        page = int(request.args.get('page', 1))
    except ValueError:
        page = 1
    per_page = 24
    total_videos = len(videos)
    total_pages = (total_videos + per_page - 1) // per_page
    
    start_idx = (page - 1) * per_page
    end_idx = start_idx + per_page
    paginated_videos = videos[start_idx:end_idx]
    
    return render_template(
        'index.html',
        videos=paginated_videos,
        categories=categories,
        selected_category=selected_cat,
        search_query=search_query,
        page=page,
        total_pages=total_pages,
        total_videos=total_videos
    )

@app.route('/api/sync', methods=['POST'])
def sync_data():
    success, msg_or_count = live_sync_scraper()
    if success:
        return jsonify({"status": "success", "message": f"Sinkronisasi berhasil! {msg_or_count} video didapatkan."})
    else:
        return jsonify({"status": "error", "message": msg_or_count}), 500

if __name__ == '__main__':
    # Jalankan di semua interface port 5000
    app.run(host='0.0.0.0', port=5000, debug=True)

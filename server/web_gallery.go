package main

import (
	"encoding/base64"
	"fmt"
	"html/template"
	"net/http"
	"strconv"

	"github.com/gorilla/mux"
	"gorm.io/gorm"
)

type WebGallery struct {
	DB       *gorm.DB
	template *template.Template
}

type galleryPageData struct {
	Photos   []GalleryPhoto
	Targets  []Target
	TargetID int
}

func NewWebGallery(db *gorm.DB) *WebGallery {
	tmpl := template.Must(template.New("gallery").Parse(galleryHTML))
	return &WebGallery{DB: db, template: tmpl}
}

func SetupWebGalleryRoutes(r *mux.Router, wg *WebGallery) {
	r.HandleFunc("/gallery", wg.galleryPage).Methods("GET")
	r.HandleFunc("/gallery/photo/{id}", wg.servePhoto).Methods("GET")
	r.HandleFunc("/gallery/data/{id}", wg.photoData).Methods("GET")
}

func (wg *WebGallery) galleryPage(w http.ResponseWriter, r *http.Request) {
	targetIDStr := r.URL.Query().Get("target_id")
	targetID := 0
	if targetIDStr != "" {
		id, err := strconv.Atoi(targetIDStr)
		if err != nil {
			http.Error(w, "invalid target_id", 400)
			return
		}
		targetID = id
	}

	var photos []GalleryPhoto
	query := wg.DB.Order("created_at DESC").Limit(100)
	if targetID > 0 {
		query = query.Where("target_id = ?", targetID)
	}
	query.Find(&photos)

	var targets []Target
	wg.DB.Find(&targets)

	data := galleryPageData{
		Photos:   photos,
		Targets:  targets,
		TargetID: targetID,
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	wg.template.Execute(w, data)
}

func (wg *WebGallery) servePhoto(w http.ResponseWriter, r *http.Request) {
	vars := mux.Vars(r)
	id, err := strconv.Atoi(vars["id"])
	if err != nil {
		http.NotFound(w, r)
		return
	}
	var photo GalleryPhoto
	if err := wg.DB.First(&photo, id).Error; err != nil {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Cache-Control", "public, max-age=3600")
	if photo.FileData != "" {
		imgBytes, err := base64.StdEncoding.DecodeString(photo.FileData)
		if err == nil {
			mime := photo.MimeType
			if mime == "" {
				mime = "application/octet-stream"
			}
			w.Header().Set("Content-Type", mime)
			w.Write(imgBytes)
			return
		}
	}
	placeholderSVG(w)
}

func (wg *WebGallery) photoData(w http.ResponseWriter, r *http.Request) {
	vars := mux.Vars(r)
	id, err := strconv.Atoi(vars["id"])
	if err != nil {
		jsonError(w, "invalid id", 400)
		return
	}
	var photo GalleryPhoto
	if err := wg.DB.First(&photo, id).Error; err != nil {
		jsonError(w, "not found", 404)
		return
	}
	jsonRespond(w, 200, photo)
}

func placeholderSVG(w http.ResponseWriter) {
	svg := `<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200"><rect fill="#1a1a3e" width="200" height="200"/><text x="100" y="100" fill="#666" text-anchor="middle" font-size="40">📷</text></svg>`
	w.Header().Set("Content-Type", "image/svg+xml")
	fmt.Fprint(w, svg)
}

var galleryHTML = `<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>🖼️ گالری</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{background:#0f0f23;color:#fff;font-family:Tahoma,sans-serif;padding:10px}
.header{text-align:center;padding:15px;background:linear-gradient(135deg,#1a1a3e,#2d2d6e);border-radius:12px;margin-bottom:15px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.card{background:#1a1a3e;border-radius:10px;overflow:hidden;cursor:pointer;transition:transform .2s}
.card:hover{transform:scale(1.05)}
.card img{width:100%;height:150px;object-fit:cover}
.card .info{padding:8px;font-size:11px;color:#aaa}
.card .badge{background:#ff6b35;color:#fff;padding:2px 6px;border-radius:4px;font-size:10px}
.filters{display:flex;gap:8px;margin-bottom:15px;flex-wrap:wrap}
.filters button{padding:8px 16px;border:none;border-radius:8px;cursor:pointer;background:#1a1a3e;color:#fff}
.filters .active{background:#2d2d6e}
select{padding:8px 16px;border-radius:8px;background:#1a1a3e;color:#fff;border:1px solid #333}
.empty{text-align:center;padding:50px;color:#666}
.modal{display:none;position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,.9);z-index:100;justify-content:center;align-items:center}
.modal img{max-width:90%;max-height:90%;border-radius:8px}
.close{position:absolute;top:20px;right:20px;font-size:30px;color:#fff;cursor:pointer}
</style>
</head>
<body>
<div class="header"><h1>🖼️ گالری وب</h1><p>{{len .Photos}} عکس</p></div>
<div class="filters">
<button class="active" onclick="filterPhotos('all',this)">همه</button>
<button onclick="filterPhotos('card',this)">💳 کارت‌دار</button>
<select onchange="changeTarget(this.value)">
<option value="0">همه اهداف</option>
{{range .Targets}}<option value="{{.ID}}" {{if eq .ID $.TargetID}}selected{{end}}>{{.DeviceName}}</option>{{end}}
</select>
</div>
<div class="grid" id="gallery">
{{if .Photos}}{{range .Photos}}
<div class="card" data-card="{{.HasCardData}}" onclick="openPhoto('/gallery/photo/{{.ID}}')">
<img src="/gallery/photo/{{.ID}}" loading="lazy">
<div class="info">{{.FileName}}{{if .HasCardData}} <span class="badge">💳</span>{{end}}</div>
</div>
{{end}}{{else}}<div class="empty">📭 عکسی نیست</div>{{end}}
</div>
<div class="modal" id="modal" onclick="closePhoto()">
<span class="close">&times;</span>
<img id="modalImg" src="">
</div>
<script>
function openPhoto(src){document.getElementById('modalImg').src=src;document.getElementById('modal').style.display='flex'}
function closePhoto(){document.getElementById('modal').style.display='none'}
function filterPhotos(type,btn){
document.querySelectorAll('.filters button').forEach(b=>b.classList.remove('active'));
btn.classList.add('active');
document.querySelectorAll('.card').forEach(c=>{
if(type==='all'||(type==='card'&&c.dataset.card==='true'))c.style.display='';
else c.style.display='none';
});function changeTarget(id){window.location.href='/gallery?target_id='+id}
</script>
</body>
</html>`

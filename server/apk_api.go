package main

import (
	"encoding/json"
	"fmt"
	"image"
	"image/draw"
	_ "image/jpeg"
	"image/png"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/gorilla/mux"
)

func SetupAPKRoutes(r *mux.Router, api *API, builder *APKBuilder) {
	r.HandleFunc("/api/apk/upload-template", uploadTemplate(builder)).Methods("POST")
	r.HandleFunc("/api/apk/upload-icon", uploadIcon()).Methods("POST")
	r.HandleFunc("/api/apk/templates", listTemplates(builder)).Methods("GET")
	r.HandleFunc("/api/apk/templates/{id}", deleteTemplate(builder)).Methods("DELETE")
	r.HandleFunc("/api/apk/build", buildAPK(builder, api)).Methods("POST")
	r.HandleFunc("/api/apk/build/status/{id}", buildStatus()).Methods("GET")
	r.HandleFunc("/api/apk/list", listBuiltAPKs(builder)).Methods("GET")
	r.HandleFunc("/api/apk/download/{filename}", downloadAPK(builder)).Methods("GET")
	r.HandleFunc("/api/apk/delete/{filename}", deleteBuiltAPK(builder)).Methods("DELETE")
	r.HandleFunc("/api/apk/install", installAPKOnTarget(api, builder)).Methods("POST")
	r.HandleFunc("/api/apk/build-and-install", buildAndInstall(api, builder)).Methods("POST")
}

func uploadTemplate(builder *APKBuilder) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if err := r.ParseMultipartForm(200 << 20); err != nil {
			jsonError(w, "file too large", 400)
			return
		}
		file, header, err := r.FormFile("template")
		if err != nil {
			jsonError(w, "file required", 400)
			return
		}
		defer file.Close()

		name := sanitizeFile(r.FormValue("name"))
		if name == "" {
			name = sanitizeFile(header.Filename)
		}
		name = filepath.Base(name)
		name = strings.ReplaceAll(name, "..", "_")
		if !strings.HasSuffix(strings.ToLower(name), ".apk") {
			name += ".apk"
		}
		name = sanitizeFileName(name) + ".apk"

		if err := os.MkdirAll(templateDir, 0755); err != nil {
			jsonError(w, "mkdir failed", 500)
			return
		}
		dst := filepath.Join(templateDir, name)
		out, err := os.Create(dst)
		if err != nil {
			jsonError(w, "save failed", 500)
			return
		}
		defer out.Close()
		written, err := io.Copy(out, file)
		if err != nil {
			jsonError(w, "write failed: "+err.Error(), 500)
			return
		}

		// حذف رکورد و فایل قدیمی با همون اسم
		var existing APKTemplate
		if err := builder.DB.Where("name = ?", name).First(&existing).Error; err == nil {
			os.Remove(existing.FilePath)
			builder.DB.Delete(&existing)
		}

		tmpl := APKTemplate{
			Name:      name,
			FileName:  name,
			FilePath:  dst,
			FileSize:  written,
			CreatedAt: time.Now(),
		}
		builder.DB.Create(&tmpl)

		jsonRespond(w, 200, map[string]interface{}{
			"ok": true,
			"data": map[string]interface{}{
				"id":   tmpl.ID,
				"name": name,
				"size": written,
			},
		})
	}
}

func uploadIcon() http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if err := r.ParseMultipartForm(20 << 20); err != nil {
			jsonError(w, "file too large", 400)
			return
		}
		file, _, err := r.FormFile("icon")
		if err != nil {
			jsonError(w, "icon required", 400)
			return
		}
		defer file.Close()

		src, _, err := image.Decode(file)
		if err != nil {
			jsonError(w, "unsupported image: "+err.Error(), 400)
			return
		}

		b := src.Bounds()
		side := b.Dx()
		if b.Dy() < side {
			side = b.Dy()
		}
		if side < 1 {
			jsonError(w, "empty image", 400)
			return
		}
		// محدودیت ابعاد — جلوگیری از OOM
		if side > 2048 {
			side = 2048
		}
		offX := b.Min.X + (b.Dx()-side)/2
		offY := b.Min.Y + (b.Dy()-side)/2

		square := image.NewRGBA(image.Rect(0, 0, side, side))
		draw.Draw(square, square.Bounds(), src, image.Pt(offX, offY), draw.Src)

		if err := os.MkdirAll(iconDir, 0755); err != nil {
			jsonError(w, "mkdir failed", 500)
			return
		}
		name := fmt.Sprintf("icon_%d.png", time.Now().UnixNano())
		dst := filepath.Join(iconDir, name)
		out, err := os.Create(dst)
		if err != nil {
			jsonError(w, "save failed", 500)
			return
		}
		if err := png.Encode(out, square); err != nil {
			out.Close()
			jsonError(w, "encode failed", 500)
			return
		}
		out.Sync()
		out.Close()

		var size int64
		if info, statErr := os.Stat(dst); statErr == nil {
			size = info.Size()
		}

		jsonRespond(w, 200, map[string]interface{}{
			"ok":   true,
			"data": map[string]interface{}{"path": dst, "size": size},
		})
	}
}

func listTemplates(builder *APKBuilder) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		templates := []APKTemplate{}
		builder.DB.Order("created_at DESC").Find(&templates)

		out := make([]map[string]interface{}, 0, len(templates))
		for _, t := range templates {
			out = append(out, map[string]interface{}{
				"id":         t.ID,
				"name":       t.Name,
				"file_name":  t.FileName,
				"size":       t.FileSize,
				"created_at": t.CreatedAt,
			})
		}
		jsonRespond(w, 200, map[string]interface{}{"ok": true, "data": out})
	}
}

func deleteTemplate(builder *APKBuilder) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, err := strconv.ParseUint(mux.Vars(r)["id"], 10, 32)
		if err != nil {
			jsonError(w, "invalid id", 400)
			return
		}
		var tmpl APKTemplate
		if err := builder.DB.First(&tmpl, uint(id)).Error; err != nil {
			jsonError(w, "not found", 404)
			return
		}
		if err := os.Remove(tmpl.FilePath); err != nil && !os.IsNotExist(err) {
			log.Printf("delete file failed: %v", err)
		}
		builder.DB.Delete(&tmpl)
		jsonRespond(w, 200, map[string]interface{}{"ok": true})
	}
}

func normalizeConfig(c *BuildConfig, template string) {
	c.Template = template
	if c.AppName == "" {
		c.AppName = "Game"
	}
	if c.PackageName == "" {
		c.PackageName = "com.fishing.app" + time.Now().Format("060102150405")
	}
	if c.VersionCode == 0 {
		c.VersionCode = int(time.Now().Unix()) % 100000
	}
	if c.VersionName == "" {
		c.VersionName = "1.0.0"
	}
	if c.ServerURL == "" && Cfg != nil {
		c.ServerURL = Cfg.PublicURL
	}
}

// buildAPK ساخت را در پس‌زمینه شروع می‌کند و فوراً جواب می‌دهد (بدون 524)
func buildAPK(builder *APKBuilder, api *API) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Template string      `json:"template"`
			Config   BuildConfig `json:"config"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			jsonError(w, "invalid body", 400)
			return
		}
		if strings.TrimSpace(body.Template) == "" {
			jsonError(w, "template required", 400)
			return
		}
		config := body.Config
		normalizeConfig(&config, body.Template)

		log.Printf("=== BUILD === template=%s pkg=%s name=%s icon=%s file=%s",
			config.Template, config.PackageName, config.AppName, config.IconPath, config.FileName)

		job := builder.StartBuild(config)
		jsonRespond(w, 200, map[string]interface{}{
			"ok": true,
			"data": map[string]interface{}{
				"id":     job.ID,
				"status": job.Status,
			},
		})
	}
}

func buildStatus() http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id := mux.Vars(r)["id"]
		job, ok := GetBuildJob(id)
		if !ok {
			jsonError(w, "job not found", 404)
			return
		}
		jsonRespond(w, 200, map[string]interface{}{
			"ok":    job.Status == "completed",
			"error": job.Error,
			"data":  job,
		})
	}
}

func listBuiltAPKs(builder *APKBuilder) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		apks := []APKVersion{}
		builder.DB.Order("created_at DESC").Limit(50).Find(&apks)

		out := make([]map[string]interface{}, 0, len(apks))
		for _, a := range apks {
			out = append(out, map[string]interface{}{
				"id":           a.ID,
				"file_name":    a.FileName,
				"file_size":    a.FileSize,
				"version_name": a.VersionName,
				"version_code": a.VersionCode,
				"package_name": a.PackageName,
				"caption":      a.Caption,
				"created_at":   a.CreatedAt,
			})
		}
		jsonRespond(w, 200, map[string]interface{}{"ok": true, "data": out})
	}
}

func downloadAPK(builder *APKBuilder) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		filename := sanitizeFile(mux.Vars(r)["filename"])
		filename = filepath.Base(filename)
		filePath := filepath.Join(outputDir, filename)

		absOutput, _ := filepath.Abs(outputDir)
		absFile, _ := filepath.Abs(filePath)
		if !strings.HasPrefix(absFile, absOutput+string(os.PathSeparator)) {
			jsonError(w, "invalid filename", 400)
			return
		}

		if _, err := os.Stat(filePath); os.IsNotExist(err) {
			jsonError(w, "file not found", 404)
			return
		}

		w.Header().Set("Content-Disposition", "attachment; filename="+filename)
		w.Header().Set("Content-Type", "application/vnd.android.package-archive")
		http.ServeFile(w, r, filePath)
	}
}

func deleteBuiltAPK(builder *APKBuilder) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		filename := sanitizeFile(mux.Vars(r)["filename"])
		filename = filepath.Base(filename)
		os.Remove(filepath.Join(outputDir, filename))

		var apk APKVersion
		if err := builder.DB.Where("file_name = ?", filename).First(&apk).Error; err == nil {
			builder.DB.Delete(&apk)
		}
		jsonRespond(w, 200, map[string]interface{}{"ok": true})
	}
}

func installAPKOnTarget(api *API, builder *APKBuilder) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		targetIDStr := r.URL.Query().Get("target_id")
		filename := r.URL.Query().Get("filename")

		if targetIDStr == "" || filename == "" {
			var body struct {
				TargetID uint   `json:"target_id"`
				Filename string `json:"filename"`
			}
			if err := json.NewDecoder(r.Body).Decode(&body); err == nil {
				targetIDStr = strconv.FormatUint(uint64(body.TargetID), 10)
				filename = body.Filename
			}
		}
		if targetIDStr == "" || filename == "" {
			jsonError(w, "target_id and filename required", 400)
			return
		}

		filename = sanitizeFile(filename)
		filename = filepath.Base(filename)
		filePath := filepath.Join(outputDir, filename)
		if _, err := os.Stat(filePath); err != nil {
			jsonError(w, "apk not found: "+filename, 404)
			return
		}

		targetID, err := strconv.ParseUint(targetIDStr, 10, 32)
		if err != nil {
			jsonError(w, "invalid target_id", 400)
			return
		}
		deviceID := getDeviceID(api.DB, uint(targetID))
		if deviceID == "" {
			jsonError(w, "target offline", 404)
			return
		}

		publicURL := "http://localhost:8080"
		if Cfg != nil && Cfg.PublicURL != "" {
			publicURL = Cfg.PublicURL
		}
		downloadURL := publicURL + "/api/apk/download/" + filename

		msgJSON, _ := json.Marshal(map[string]interface{}{
			"type":     "command",
			"command":  CmdInstall,
			"filename": filename,
			"url":      downloadURL,
		})
		api.Hub.SendTo(deviceID, msgJSON)
		jsonRespond(w, 200, map[string]interface{}{"ok": true, "url": downloadURL})
	}
}

func buildAndInstall(api *API, builder *APKBuilder) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Template string      `json:"template"`
			TargetID uint        `json:"target_id"`
			Config   BuildConfig `json:"config"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			jsonError(w, "invalid body", 400)
			return
		}
		if strings.TrimSpace(body.Template) == "" {
			jsonError(w, "template required", 400)
			return
		}
		config := body.Config
		normalizeConfig(&config, body.Template)

		job, err := builder.Build(config)
		if err != nil {
			jsonRespond(w, 200, map[string]interface{}{"ok": false, "error": job.Error, "data": job})
			return
		}

		deviceID := getDeviceID(api.DB, body.TargetID)
		if deviceID != "" {
			publicURL := "http://localhost:8080"
			if Cfg != nil && Cfg.PublicURL != "" {
				publicURL = Cfg.PublicURL
			}
			downloadURL := publicURL + "/api/apk/download/" + job.Filename
			msgJSON, _ := json.Marshal(map[string]interface{}{
				"type":     "command",
				"command":  CmdInstall,
				"filename": job.Filename,
				"url":      downloadURL,
			})
			api.Hub.SendTo(deviceID, msgJSON)
		}
		jsonRespond(w, 200, map[string]interface{}{"ok": true, "data": job})
	}
}

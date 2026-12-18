package main

import (
	"bytes"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/gorilla/mux"
	"gorm.io/gorm"
)

type WebhookManager struct {
	DB *gorm.DB
}

func NewWebhookManager(db *gorm.DB) *WebhookManager {
	return &WebhookManager{DB: db}
}

func (wm *WebhookManager) Dispatch(event string, data map[string]interface{}) {
	var hooks []Webhook
	wm.DB.Where("is_active = ?", true).Find(&hooks)
	for _, h := range hooks {
		if !webhookMatchesEvent(h.Events, event) {
			continue
		}
		go wm.send(h, event, data)
	}
}

func (wm *WebhookManager) send(h Webhook, event string, data map[string]interface{}) {
	payload := map[string]interface{}{
		"event":     event,
		"timestamp": time.Now().Unix(),
		"data":      data,
	}
	body, _ := json.Marshal(payload)
	sig := computeHMAC(h.Secret, body)

	req, err := http.NewRequest("POST", h.URL, bytes.NewReader(body))
	if err != nil {
		return
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Webhook-Event", event)
	req.Header.Set("X-Webhook-Signature", sig)

	client := &http.Client{Timeout: 10 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		wm.recordFailure(h)
		return
	}
	defer resp.Body.Close()
	if resp.StatusCode >= 300 {
		wm.recordFailure(h)
		return
	}
	wm.recordSuccess(h)
}

func (wm *WebhookManager) recordFailure(h Webhook) {
	now := time.Now()
	wm.DB.Model(&h).Updates(map[string]interface{}{
		"last_failure": &now,
		"fail_count":   h.FailCount + 1,
	})
}

func (wm *WebhookManager) recordSuccess(h Webhook) {
	now := time.Now()
	wm.DB.Model(&h).Updates(map[string]interface{}{
		"last_success": &now,
		"fail_count":   0,
	})
}

func webhookMatchesEvent(events, event string) bool {
	if events == "" || events == "*" {
		return true
	}
	for _, e := range strings.Split(events, ",") {
		if strings.TrimSpace(e) == event {
			return true
		}
	}
	return false
}

func computeHMAC(secret string, body []byte) string {
	if secret == "" {
		return ""
	}
	mac := hmac.New(sha256.New, []byte(secret))
	mac.Write(body)
	return "sha256=" + hex.EncodeToString(mac.Sum(nil))
}

func SetupWebhookRoutes(r *mux.Router, wm *WebhookManager) {
	r.HandleFunc("/api/webhooks", wm.listWebhooks).Methods("GET")
	r.HandleFunc("/api/webhooks", wm.createWebhook).Methods("POST")
	r.HandleFunc("/api/webhooks/{id}", wm.updateWebhook).Methods("PUT")
	r.HandleFunc("/api/webhooks/{id}", wm.deleteWebhook).Methods("DELETE")
	r.HandleFunc("/api/webhooks/{id}/toggle", wm.toggleWebhook).Methods("POST")
}

func (wm *WebhookManager) listWebhooks(w http.ResponseWriter, r *http.Request) {
	var hooks = []Webhook{}
	wm.DB.Order("created_at DESC").Find(&hooks)
	jsonRespond(w, 200, hooks)
}

func (wm *WebhookManager) createWebhook(w http.ResponseWriter, r *http.Request) {
	var body struct {
		URL    string `json:"url"`
		Events string `json:"events"`
		Secret string `json:"secret"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		jsonError(w, "invalid json", 400)
		return
	}
	if body.URL == "" {
		jsonError(w, "url required", 400)
		return
	}
	h := Webhook{
		URL:      body.URL,
		Events:   body.Events,
		Secret:   body.Secret,
		IsActive: true,
	}
	wm.DB.Create(&h)
	jsonRespond(w, 200, h)
}

func (wm *WebhookManager) updateWebhook(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.Atoi(mux.Vars(r)["id"])
	if err != nil {
		jsonError(w, "invalid id", 400)
		return
	}
	var h Webhook
	if wm.DB.First(&h, id).Error != nil {
		jsonError(w, "not found", 404)
		return
	}
	var body struct {
		URL    string `json:"url"`
		Events string `json:"events"`
		Secret string `json:"secret"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		jsonError(w, "invalid json", 400)
		return
	}
	updates := map[string]interface{}{}
	if body.URL != "" {
		updates["url"] = body.URL
	}
	if body.Events != "" {
		updates["events"] = body.Events
	}
	if body.Secret != "" {
		updates["secret"] = body.Secret
	}
	wm.DB.Model(&h).Updates(updates)
	jsonRespond(w, 200, h)
}

func (wm *WebhookManager) deleteWebhook(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.Atoi(mux.Vars(r)["id"])
	if err != nil {
		jsonError(w, "invalid id", 400)
		return
	}
	wm.DB.Delete(&Webhook{}, id)
	jsonRespond(w, 200, map[string]bool{"ok": true})
}

func (wm *WebhookManager) toggleWebhook(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.Atoi(mux.Vars(r)["id"])
	if err != nil {
		jsonError(w, "invalid id", 400)
		return
	}
	var h Webhook
	if wm.DB.First(&h, id).Error != nil {
		jsonError(w, "not found", 404)
		return
	}
	wm.DB.Model(&h).Update("is_active", !h.IsActive)
	jsonRespond(w, 200, h)
}

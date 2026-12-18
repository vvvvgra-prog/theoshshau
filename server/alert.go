package main

import (
	"encoding/json"
	"log"
	"net/http"
	"strconv"
	"time"

	"github.com/gorilla/mux"
	"gorm.io/gorm"
)

type AlertManager struct {
	DB  *gorm.DB
	Hub *Hub
}

func NewAlertManager(db *gorm.DB, hub *Hub) *AlertManager {
	return &AlertManager{DB: db, Hub: hub}
}

func SetupAlertRoutes(r *mux.Router, am *AlertManager) {
	r.HandleFunc("/api/alerts", am.getAlerts).Methods("GET")
	r.HandleFunc("/api/alerts/unread", am.getUnreadAlerts).Methods("GET")
	r.HandleFunc("/api/alerts/mark-read", am.markRead).Methods("POST")
	r.HandleFunc("/api/alerts/{id}", am.getAlert).Methods("GET")
}

func (am *AlertManager) TriggerAlert(alertType, title, message string, targetID uint) {
	alert := AlertLog{
		Type:      alertType,
		Title:     title,
		Message:   message,
		TargetID:  targetID,
		Sent:      false,
		CreatedAt: time.Now(),
	}
	if err := am.DB.Create(&alert).Error; err != nil {
		logErrorf("alert save failed: %v", err)
		return
	}
	logInfof("[ALERT] %s - %s", title, message)

	for _, h := range getActiveWebhooks() {
		if webhookMatchesEvent(h.Events, "alert") {
			go webhookMgr.Dispatch("alert", map[string]interface{}{
				"type":      alertType,
				"title":     title,
				"message":   message,
				"target_id": targetID,
			})
			break
		}
	}

	data := map[string]interface{}{
		"type":      "alert",
		"title":     title,
		"message":   message,
		"target_id": targetID,
	}
	jsonData, _ := json.Marshal(data)
	if am.Hub != nil {
		select {
		case am.Hub.Broadcast <- jsonData:
		default:
		}
	}
}

func getActiveWebhooks() []Webhook {
	var hooks []Webhook
	DB.Where("is_active = ?", true).Find(&hooks)
	return hooks
}

func (am *AlertManager) getAlerts(w http.ResponseWriter, r *http.Request) {
	alerts := []AlertLog{}
	limit := parseLimit(r, 50)
	am.DB.Order("created_at DESC").Limit(limit).Find(&alerts)
	jsonRespond(w, 200, alerts)
}

func (am *AlertManager) getUnreadAlerts(w http.ResponseWriter, r *http.Request) {
	alerts := []AlertLog{}
	am.DB.Where("sent = ?", false).Order("created_at DESC").Find(&alerts)
	jsonRespond(w, 200, alerts)
}

func (am *AlertManager) markRead(w http.ResponseWriter, r *http.Request) {
	am.DB.Model(&AlertLog{}).Where("sent = ?", false).Update("sent", true)
	jsonRespond(w, 200, map[string]bool{"ok": true})
}

func (am *AlertManager) getAlert(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseUint(mux.Vars(r)["id"], 10, 32)
	if err != nil {
		jsonError(w, "invalid id", 400)
		return
	}
	var alert AlertLog
	if err := am.DB.First(&alert, uint(id)).Error; err != nil {
		jsonError(w, "not found", 404)
		return
	}
	jsonRespond(w, 200, alert)
}

// ruleEngine و webhookMgr به صورت global (در main.go set شدن)
var ruleEngine *AlertRules
var webhookMgr *WebhookManager

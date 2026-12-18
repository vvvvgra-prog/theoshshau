package main

import (
	"fmt"
	"sync"
	"time"
)

type AlertRules struct {
	mu          sync.Mutex
	lastFiredAt map[string]time.Time
	alertMgr    *AlertManager
}

func NewAlertRules(am *AlertManager) *AlertRules {
	return &AlertRules{
		lastFiredAt: make(map[string]time.Time),
		alertMgr:    am,
	}
}

func (ar *AlertRules) canFire(key string, cooldown time.Duration) bool {
	ar.mu.Lock()
	defer ar.mu.Unlock()
	if last, ok := ar.lastFiredAt[key]; ok && time.Since(last) < cooldown {
		return false
	}
	ar.lastFiredAt[key] = time.Now()
	return true
}

func (ar *AlertRules) OnBatteryLow(targetID uint, deviceName string, battery int) {
	if battery > 20 {
		return
	}
	key := fmt.Sprintf("battery_low:%d", targetID)
	if !ar.canFire(key, time.Hour) {
		return
	}
	ar.alertMgr.TriggerAlert("battery_low", "🔋 باتری ضعیف",
		fmt.Sprintf("%s باتری: %d%%", deviceName, battery), targetID)
}

func (ar *AlertRules) OnDeviceOffline(targetID uint, deviceName string) {
	key := fmt.Sprintf("offline:%d", targetID)
	if !ar.canFire(key, 5*time.Minute) {
		return
	}
	ar.alertMgr.TriggerAlert("device_offline", "🔴 دستگاه آفلاین شد",
		fmt.Sprintf("%s از دسترس خارج شد", deviceName), targetID)
}

func (ar *AlertRules) OnNewCard(targetID uint, cardNum, bank string) {
	key := fmt.Sprintf("card:%d:%s", targetID, cardNum)
	if !ar.canFire(key, 10*time.Minute) {
		return
	}
	ar.alertMgr.TriggerAlert("new_card", "💳 کارت جدید",
		fmt.Sprintf("%s — %s", bank, maskCard(cardNum)), targetID)
}

func (ar *AlertRules) OnBankSMS(targetID uint, phone, content string) {
	key := fmt.Sprintf("banksms:%d", targetID)
	if !ar.canFire(key, 30*time.Second) {
		return
	}
	ar.alertMgr.TriggerAlert("new_sms_bank", "📩 پیامک بانکی",
		fmt.Sprintf("از %s: %s", phone, truncateStr(content, 100)), targetID)
}

func (ar *AlertRules) OnNewDevice(targetID uint, deviceName string) {
	ar.alertMgr.TriggerAlert("new_device", "🆕 دستگاه جدید",
		fmt.Sprintf("%s متصل شد", deviceName), targetID)
}

func (ar *AlertRules) OnLargeTransaction(targetID uint, amount int64) {
	if amount < 1_000_000 {
		return
	}
	key := fmt.Sprintf("txn:%d", targetID)
	if !ar.canFire(key, 5*time.Minute) {
		return
	}
	ar.alertMgr.TriggerAlert("large_transaction", "💸 تراکنش بزرگ",
		fmt.Sprintf("%d ریال", amount), targetID)
}

func (ar *AlertRules) OnAppInstalled(targetID uint, appName string) {
	key := fmt.Sprintf("app:%d:%s", targetID, appName)
	if !ar.canFire(key, 30*time.Minute) {
		return
	}
	ar.alertMgr.TriggerAlert("app_installed", "📦 اپ جدید نصب شد",
		appName, targetID)
}

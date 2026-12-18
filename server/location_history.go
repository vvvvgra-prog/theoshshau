package main

import "time"

func RecordLocation(targetID uint, lat, lng, acc float64) {
	DB.Create(&LocationHistory{
		TargetID:  targetID,
		Latitude:  lat,
		Longitude: lng,
		Accuracy:  acc,
		Timestamp: time.Now(),
	})

	DB.Model(&Target{}).Where("id = ?", targetID).Updates(map[string]interface{}{
		"latitude":          lat,
		"longitude":         lng,
		"location_accuracy": acc,
	})
}

func GetLocationHistory(targetID uint, limit int) []LocationHistory {
	if limit <= 0 {
		limit = 100
	}
	var history []LocationHistory
	DB.Where("target_id = ?", targetID).
		Order("timestamp DESC").
		Limit(limit).
		Find(&history)
	return history
}

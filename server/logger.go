package main

import (
	"log"
	"os"
)

var debugMode = os.Getenv("LOG_LEVEL") == "debug"

func logInfof(format string, args ...interface{}) {
	log.Printf("[INFO] "+format, args...)
}

func logWarnf(format string, args ...interface{}) {
	log.Printf("[WARN] "+format, args...)
}

func logErrorf(format string, args ...interface{}) {
	log.Printf("[ERROR] "+format, args...)
}

func logDebugf(format string, args ...interface{}) {
	if debugMode {
		log.Printf("[DEBUG] "+format, args...)
	}
}

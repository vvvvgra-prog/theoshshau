package main

import "embed"

//go:embed admin_templates/*.html
var adminFS embed.FS

//go:embed static/*
var adminStaticFS embed.FS

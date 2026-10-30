//go:build makersvault_native_qualification && (!windows || !amd64)

package main

import "context"

func runDesktop(_ context.Context, r *receipt) { r.Outcome = "platform_unsupported" }

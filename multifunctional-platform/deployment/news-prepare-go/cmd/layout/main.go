package main

import (
	"context"
	"fmt"
	prepare "news113/news-prepare"
	"os"
	"time"
)

func main() {
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	c := prepare.PreparationCycle{Instance: os.Getenv("EDITORIAL_INSTANCE_ID")}
	if err := c.OpenDatabases(ctx, true); err != nil {
		fmt.Println("NEWS_LAYOUT_DENIED")
		os.Exit(1)
	}
	defer c.CloseDatabases()
	fmt.Println("NEWS_LAYOUT_READONLY_OK")
}

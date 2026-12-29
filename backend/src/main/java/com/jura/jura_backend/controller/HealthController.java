package com.jura.jura_backend.controller;

import com.jura.jura_backend.client.PythonRagClient;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import javax.sql.DataSource;
import java.sql.Connection;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;

@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
@Tag(name = "Health", description = "Backend liveness and dependency readiness endpoints")
public class HealthController {

    private final PythonRagClient pythonRagClient;
    private final DataSource dataSource;

    @GetMapping("/health")
    @Operation(summary = "Backend liveness status", description = "Returns liveness status of the Spring Boot process")
    public ResponseEntity<Map<String, Object>> getHealth() {
        Map<String, Object> health = new LinkedHashMap<>();
        health.put("status", "UP");
        health.put("service", "jura-backend");
        health.put("timestamp", Instant.now().toString());
        return ResponseEntity.ok(health);
    }

    @GetMapping("/ready")
    @Operation(summary = "Backend readiness status", description = "Checks PostgreSQL and Python AI Engine / Qdrant connectivity")
    public ResponseEntity<Map<String, Object>> getReadiness() {
        boolean dbUp = isDatabaseUp();
        boolean pythonHealthy = pythonRagClient.isHealthy();
        Map<String, Object> pythonReadiness = pythonHealthy ? pythonRagClient.checkReadiness() : Map.of("ready", false);
        boolean pythonReady = Boolean.TRUE.equals(pythonReadiness.get("ready"));
        boolean overallReady = dbUp && pythonHealthy && pythonReady;

        Map<String, Object> components = new LinkedHashMap<>();
        components.put("database", dbUp ? "UP" : "DOWN");
        components.put("pythonAiEngine", pythonHealthy ? "UP" : "DOWN");
        components.put("pythonDependenciesReady", pythonReady ? "UP" : "DOWN");

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("status", overallReady ? "UP" : "DOWN");
        body.put("ready", overallReady);
        body.put("service", "jura-backend");
        body.put("timestamp", Instant.now().toString());
        body.put("components", components);

        return ResponseEntity.status(overallReady ? HttpStatus.OK : HttpStatus.SERVICE_UNAVAILABLE).body(body);
    }

    private boolean isDatabaseUp() {
        try (Connection conn = dataSource.getConnection()) {
            return conn.isValid(2);
        } catch (Exception ex) {
            return false;
        }
    }
}

package com.jura.jura_backend.config;

import io.jsonwebtoken.io.Decoders;
import io.jsonwebtoken.io.DecodingException;
import jakarta.annotation.PostConstruct;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

import java.net.URI;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * Fails fast on startup when production-like profiles run with missing or default secrets/config.
 */
@Component
@RequiredArgsConstructor
public class StartupSecretValidator {

    private static final Set<String> PROD_PROFILES = Set.of("prod", "production");
    private static final String DEV_JWT_FALLBACK = "404E635266556A586E3272357538782F413F4428472B4B6250645367566B5970";
    private static final int MIN_JWT_SECRET_BYTES = 32;

    private final Environment environment;

    @Value("${app.jwt.secret:}")
    private String jwtSecret;

    @Value("${app.jwt.issuer:}")
    private String jwtIssuer;

    @Value("${app.jwt.audience:}")
    private String jwtAudience;

    @Value("${app.cors.allowed-origins:}")
    private List<String> corsAllowedOrigins;

    @Value("${app.internal.api-token:}")
    private String internalApiToken;

    @Value("${spring.datasource.password:}")
    private String dbPassword;

    @PostConstruct
    public void validate() {
        boolean isProd = Arrays.stream(environment.getActiveProfiles())
                .map(String::toLowerCase)
                .anyMatch(PROD_PROFILES::contains);
        if (!isProd) {
            return;
        }
        validateProductionJwtSecret();
        if (jwtIssuer == null || jwtIssuer.isBlank()) {
            throw new IllegalStateException("JWT_ISSUER must be explicitly configured in production profiles");
        }
        if (jwtAudience == null || jwtAudience.isBlank()) {
            throw new IllegalStateException("JWT_AUDIENCE must be explicitly configured in production profiles");
        }
        validateProductionCorsOrigins();
        if (internalApiToken == null || internalApiToken.isBlank()) {
            throw new IllegalStateException("INTERNAL_API_TOKEN must be configured in production profiles");
        }
        if (dbPassword == null || dbPassword.isBlank() || "postgres".equals(dbPassword)) {
            throw new IllegalStateException("DATABASE_PASSWORD must not use the default value in production profiles");
        }
    }

    private void validateProductionJwtSecret() {
        if (jwtSecret == null || jwtSecret.isBlank() || DEV_JWT_FALLBACK.equals(jwtSecret.trim())) {
            throw new IllegalStateException("JWT_SECRET must be explicitly configured in production profiles");
        }
        byte[] keyBytes;
        try {
            keyBytes = Decoders.BASE64.decode(jwtSecret.trim());
        } catch (DecodingException | IllegalArgumentException ex) {
            throw new IllegalStateException("JWT_SECRET must be valid Base64 in production profiles", ex);
        }
        if (keyBytes.length < MIN_JWT_SECRET_BYTES) {
            throw new IllegalStateException(
                    "JWT_SECRET must decode to at least 32 bytes (256 bits) in production profiles"
            );
        }
    }

    private void validateProductionCorsOrigins() {
        List<String> origins = corsAllowedOrigins == null ? List.of() : corsAllowedOrigins.stream()
                .map(String::trim)
                .filter(s -> !s.isEmpty())
                .toList();
        if (origins.isEmpty()) {
            throw new IllegalStateException("CORS_ALLOWED_ORIGINS must be explicitly configured in production profiles");
        }
        for (String origin : origins) {
            if (origin.contains("*")) {
                throw new IllegalStateException("Wildcard CORS origins are forbidden in production profiles");
            }
            if (!origin.toLowerCase(Locale.ROOT).startsWith("https://")) {
                throw new IllegalStateException("Production CORS origins must use HTTPS: " + origin);
            }
            String host = parseHost(origin);
            if ("localhost".equalsIgnoreCase(host) || "127.0.0.1".equals(host) || "::1".equals(host)) {
                throw new IllegalStateException("Localhost CORS origins are forbidden in production profiles: " + origin);
            }
        }
    }

    private String parseHost(String origin) {
        try {
            String host = URI.create(origin).getHost();
            return host != null ? host : origin;
        } catch (IllegalArgumentException ex) {
            return origin;
        }
    }
}

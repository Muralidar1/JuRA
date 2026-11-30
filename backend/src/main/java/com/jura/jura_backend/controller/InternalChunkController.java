package com.jura.jura_backend.controller;

import com.jura.jura_backend.dto.corpus.ChunkHydrationRequest;
import com.jura.jura_backend.dto.corpus.ChunkHydrationResponse;
import com.jura.jura_backend.dto.corpus.ChunkRegistrationRequest;
import com.jura.jura_backend.dto.corpus.ChunkRegistrationResponse;
import com.jura.jura_backend.dto.corpus.ChunkSearchRequest;
import com.jura.jura_backend.dto.corpus.ChunkSearchResponse;
import com.jura.jura_backend.dto.corpus.RelationExpandRequest;
import com.jura.jura_backend.dto.corpus.RelationExpandResponse;
import com.jura.jura_backend.exception.ForbiddenOperationException;
import com.jura.jura_backend.service.ChunkHydrationService;
import com.jura.jura_backend.service.ChunkRegistrationService;
import com.jura.jura_backend.service.ChunkSearchService;
import com.jura.jura_backend.service.RelationExpansionService;
import io.swagger.v3.oas.annotations.Hidden;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.env.Environment;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.Set;

@Hidden
@RestController
@RequestMapping("/api/internal/chunks")
@RequiredArgsConstructor
public class InternalChunkController {

    private static final Set<String> UNAUTHENTICATED_DEV_PROFILES = Set.of("test", "dev");

    private final ChunkHydrationService chunkHydrationService;
    private final ChunkRegistrationService chunkRegistrationService;
    private final ChunkSearchService chunkSearchService;
    private final RelationExpansionService relationExpansionService;
    private final Environment environment;

    @Value("${app.internal.api-token:}")
    private String internalApiToken;

    @PostMapping("/hydrate")
    public ResponseEntity<ChunkHydrationResponse> hydrateChunks(
            @RequestHeader(value = "X-Internal-Token", required = false) String providedToken,
            @Valid @RequestBody ChunkHydrationRequest request
    ) {
        validateInternalToken(providedToken);
        return ResponseEntity.ok(chunkHydrationService.hydrateChunks(request));
    }

    @PostMapping("/register")
    public ResponseEntity<ChunkRegistrationResponse> registerChunks(
            @RequestHeader(value = "X-Internal-Token", required = false) String providedToken,
            @Valid @RequestBody ChunkRegistrationRequest request
    ) {
        validateInternalToken(providedToken);
        return ResponseEntity.ok(chunkRegistrationService.registerChunks(request));
    }

    @PostMapping("/search")
    public ResponseEntity<ChunkSearchResponse> searchChunks(
            @RequestHeader(value = "X-Internal-Token", required = false) String providedToken,
            @Valid @RequestBody ChunkSearchRequest request
    ) {
        validateInternalToken(providedToken);
        return ResponseEntity.ok(chunkSearchService.search(request));
    }

    @PostMapping("/relations/expand")
    public ResponseEntity<RelationExpandResponse> expandRelations(
            @RequestHeader(value = "X-Internal-Token", required = false) String providedToken,
            @Valid @RequestBody RelationExpandRequest request
    ) {
        validateInternalToken(providedToken);
        return ResponseEntity.ok(relationExpansionService.expand(request));
    }

    private void validateInternalToken(String providedToken) {
        boolean tokenConfigured = internalApiToken != null && !internalApiToken.isBlank();
        if (!tokenConfigured) {
            boolean isDevOrTest = Arrays.stream(environment.getActiveProfiles())
                    .map(String::toLowerCase)
                    .anyMatch(UNAUTHENTICATED_DEV_PROFILES::contains);
            if (isDevOrTest) {
                return;
            }
            throw new ForbiddenOperationException("Internal API authentication is not configured");
        }

        if (providedToken == null || providedToken.isBlank()) {
            throw new ForbiddenOperationException("Missing internal service token");
        }

        byte[] expectedBytes = internalApiToken.getBytes(StandardCharsets.UTF_8);
        byte[] providedBytes = providedToken.getBytes(StandardCharsets.UTF_8);
        if (!MessageDigest.isEqual(expectedBytes, providedBytes)) {
            throw new ForbiddenOperationException("Invalid internal service token");
        }
    }
}

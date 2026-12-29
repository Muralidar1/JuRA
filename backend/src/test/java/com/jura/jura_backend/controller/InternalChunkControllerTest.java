package com.jura.jura_backend.controller;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.jura.jura_backend.dto.corpus.ChunkHydrationRequest;
import com.jura.jura_backend.dto.corpus.ChunkHydrationResponse;
import com.jura.jura_backend.exception.ForbiddenOperationException;
import com.jura.jura_backend.service.ChunkHydrationService;
import com.jura.jura_backend.service.ChunkRegistrationService;
import com.jura.jura_backend.service.ChunkSearchService;
import com.jura.jura_backend.service.RelationExpansionService;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import java.util.List;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@Timeout(value = 60, unit = TimeUnit.SECONDS)
@SpringBootTest(properties = "app.internal.api-token=test-internal-secret-value")
@AutoConfigureMockMvc
@ActiveProfiles("test")
class InternalChunkControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @MockitoBean
    private ChunkHydrationService chunkHydrationService;

    @MockitoBean
    private ChunkRegistrationService chunkRegistrationService;

    @Test
    void shouldAcceptCorrectTokenAndRejectMissingOrInvalidTokenWithoutLeakingSecret() throws Exception {
        UUID releaseId = UUID.randomUUID();
        ChunkHydrationRequest req = ChunkHydrationRequest.builder()
                .corpusReleaseId(releaseId)
                .chunkIds(List.of("chunk-1"))
                .build();
        when(chunkHydrationService.hydrateChunks(any())).thenReturn(
                ChunkHydrationResponse.builder()
                        .corpusReleaseId(releaseId)
                        .chunks(List.of())
                        .missingChunkIds(List.of("chunk-1"))
                        .build()
        );
        String body = objectMapper.writeValueAsString(req);

        // 1. Correct token -> 200 OK
        mockMvc.perform(post("/api/internal/chunks/hydrate")
                        .header("X-Internal-Token", "test-internal-secret-value")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isOk());

        // 2. Missing token -> 403 Forbidden
        MvcResult missingRes = mockMvc.perform(post("/api/internal/chunks/hydrate")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isForbidden())
                .andReturn();
        assertFalse(missingRes.getResponse().getContentAsString().contains("test-internal-secret-value"));

        // 3. Incorrect token -> 403 Forbidden
        MvcResult wrongRes = mockMvc.perform(post("/api/internal/chunks/hydrate")
                        .header("X-Internal-Token", "wrong-token")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isForbidden())
                .andReturn();
        assertFalse(wrongRes.getResponse().getContentAsString().contains("test-internal-secret-value"));
    }

    @Test
    void shouldFailClosedInProductionProfileWhenTokenBlankAndAllowTestProfileWhenBlank() {
        ChunkHydrationService mockService = mock(ChunkHydrationService.class);
        ChunkRegistrationService mockRegService = mock(ChunkRegistrationService.class);
        UUID releaseId = UUID.randomUUID();
        ChunkHydrationRequest req = ChunkHydrationRequest.builder()
                .corpusReleaseId(releaseId)
                .chunkIds(List.of("chunk-1"))
                .build();
        when(mockService.hydrateChunks(any())).thenReturn(
                ChunkHydrationResponse.builder()
                        .corpusReleaseId(releaseId)
                        .chunks(List.of())
                        .missingChunkIds(List.of("chunk-1"))
                        .build()
        );

        // 1. Non-test/non-dev profile (e.g. prod) with blank token -> fails closed
        MockEnvironment prodEnv = new MockEnvironment().withProperty("spring.profiles.active", "prod");
        prodEnv.setActiveProfiles("prod");
        InternalChunkController prodController = new InternalChunkController(
                mockService, mockRegService, mock(ChunkSearchService.class), mock(RelationExpansionService.class), prodEnv);
        ReflectionTestUtils.setField(prodController, "internalApiToken", "");
        assertThrows(ForbiddenOperationException.class, () -> prodController.hydrateChunks(null, req));

        // 2. Default (no active profiles) with blank token -> fails closed
        MockEnvironment defaultEnv = new MockEnvironment();
        InternalChunkController defaultController = new InternalChunkController(
                mockService, mockRegService, mock(ChunkSearchService.class), mock(RelationExpansionService.class), defaultEnv);
        ReflectionTestUtils.setField(defaultController, "internalApiToken", "");
        assertThrows(ForbiddenOperationException.class, () -> defaultController.hydrateChunks(null, req));

        // 3. Explicit test profile with blank token -> allowed
        MockEnvironment testEnv = new MockEnvironment();
        testEnv.setActiveProfiles("test");
        InternalChunkController testController = new InternalChunkController(
                mockService, mockRegService, mock(ChunkSearchService.class), mock(RelationExpansionService.class), testEnv);
        ReflectionTestUtils.setField(testController, "internalApiToken", "");
        assertEquals(200, testController.hydrateChunks(null, req).getStatusCode().value());
    }
}

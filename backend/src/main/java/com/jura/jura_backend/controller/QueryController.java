package com.jura.jura_backend.controller;

import com.jura.jura_backend.dto.query.LegalQueryResponse;
import com.jura.jura_backend.dto.query.SubmitQueryRequest;
import com.jura.jura_backend.service.QueryOrchestrationService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.core.userdetails.UserDetails;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.UUID;

@RestController
@RequestMapping("/api/queries")
@RequiredArgsConstructor
@Tag(name = "Queries", description = "Phase 6 legal query orchestration and lifecycle endpoints")
@SecurityRequirement(name = "BearerAuth")
public class QueryController {

    private final QueryOrchestrationService queryOrchestrationService;

    @PostMapping
    @Operation(summary = "Submit a legal research query", description = "Creates a tracked query, calls Python RAG outside DB transaction, and persists the result")
    public ResponseEntity<LegalQueryResponse> submitQuery(
            @AuthenticationPrincipal UserDetails userDetails,
            @Valid @RequestBody SubmitQueryRequest request
    ) {
        return ResponseEntity.ok(queryOrchestrationService.submitQuery(userDetails.getUsername(), request));
    }

    @GetMapping("/{queryId}")
    @Operation(summary = "Get a tracked query by ID", description = "Returns query lifecycle status and stored response for the owning user")
    public ResponseEntity<LegalQueryResponse> getQuery(
            @AuthenticationPrincipal UserDetails userDetails,
            @PathVariable("queryId") UUID queryId
    ) {
        return ResponseEntity.ok(queryOrchestrationService.getQuery(userDetails.getUsername(), queryId));
    }

    @GetMapping
    @Operation(summary = "List user queries", description = "Lists legal queries submitted by the authenticated user")
    public ResponseEntity<List<LegalQueryResponse>> getUserQueries(
            @AuthenticationPrincipal UserDetails userDetails
    ) {
        return ResponseEntity.ok(queryPersistenceList(userDetails.getUsername()));
    }

    private List<LegalQueryResponse> queryPersistenceList(String email) {
        return queryOrchestrationService.getUserQueries(email);
    }
}

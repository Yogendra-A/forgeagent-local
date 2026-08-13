from forge_agent.audit.logger import mask_sensitive_data

def test_credentials_masking():
    # Test typical secret declarations in JSON/strings
    input_str_1 = '{"api_key": "xoxp-12345-67890-abcdef", "other": "public"}'
    input_str_2 = 'password=mySuperSecretPassword123'
    input_str_3 = 'session_token : "abc123xyz"'
    
    masked_1 = mask_sensitive_data(input_str_1)
    masked_2 = mask_sensitive_data(input_str_2)
    masked_3 = mask_sensitive_data(input_str_3)
    
    assert "xoxp-12345-67890-abcdef" not in masked_1
    assert "[MASKED]" in masked_1
    assert "mySuperSecretPassword123" not in masked_2
    assert "[MASKED]" in masked_2
    assert "abc123xyz" not in masked_3
    assert "[MASKED]" in masked_3

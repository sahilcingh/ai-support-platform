package com.aishield.shared.exception;

public class ResourceNotFoundException extends BaseException{
    public ResourceNotFoundException(String resource, String identifier) {
        super(resource + "not found: " + identifier, 404);
    }
}

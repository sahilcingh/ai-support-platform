package com.aishield.ingestion.service;

import org.apache.tika.metadata.Metadata;
import org.apache.tika.parser.AutoDetectParser;
import org.apache.tika.parser.ParseContext;
import org.apache.tika.sax.BodyContentHandler;
import org.springframework.stereotype.Service;

import java.io.FileInputStream;
import java.io.InputStream;

@Service
public class TikaParserService {

    public String extractText(String filePath) {
        try (InputStream stream = new FileInputStream(filePath)) {
            BodyContentHandler handler = new BodyContentHandler(-1);
            AutoDetectParser parser = new AutoDetectParser();
            Metadata metadata = new Metadata();
            ParseContext context = new ParseContext();

            parser.parse(stream, handler, metadata, context);
            return handler.toString().trim();

        } catch (Exception e) {
            throw new RuntimeException("Failed to parse document: " + e.getMessage());
        }
    }
}

import pymongo
import datetime
import os
from collections import defaultdict
from dotenv import load_dotenv
load_dotenv()

def get_type_name(value):
    if value is None:
        return "null"
    elif isinstance(value, str):
        return "string"
    elif isinstance(value, bool):
        return "boolean"
    elif isinstance(value, int):
        return "integer"
    elif isinstance(value, float):
        return "float"
    elif isinstance(value, datetime.datetime):
        return "date"
    elif isinstance(value, list):
        if value:
            element_types = [get_type_name(x) for x in value[:3]]
            if len(set(element_types)) == 1:
                return f"array({element_types[0]})"
            else:
                return "array(mixed)"
        else:
            return "array"
    elif isinstance(value, dict):
        return "object"
    else:
        return type(value).__name__

def detect_field_types(collection, sample_size=100):
    field_types = defaultdict(set)
    sample_docs = collection.aggregate([{"$sample": {"size": sample_size}}])
    for doc in sample_docs:
        analyze_document(doc, "", field_types)
    return field_types

def analyze_document(doc, prefix, field_types):
    for key, value in doc.items():
        if key == "_id":
            continue
        field_path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            field_types[field_path].add("object")
            analyze_document(value, field_path, field_types)
        elif isinstance(value, list):
            if value:
                if all(isinstance(x, dict) for x in value):
                    field_types[field_path].add(f"array(object)")
                    analyze_document(value[0], f"{field_path}[]", field_types)
                else:
                    element_types = {get_type_name(x) for x in value[:3]}
                    type_str = ",".join(sorted(element_types))
                    field_types[field_path].add(f"array({type_str})")
            else:
                field_types[field_path].add("array")
        else:
            field_types[field_path].add(get_type_name(value))

def extract_metadata(mongo_uri, db_name, output_file):
    try:
        client = pymongo.MongoClient(mongo_uri)
        with open(output_file, 'w',encoding='utf-8', errors='replace') as f:
            instructions_path = "Fine_Tuning/Instructions.txt"
            try:
                with open(instructions_path, 'r',encoding='utf-8', errors='replace') as instr:
                    f.write(instr.read())
                    f.write("\n\n")
            except FileNotFoundError:
                print(f"Warning: '{instructions_path}' not found, skipping injection.")
            f.write("DATABASE METADATA AND SCHEMA OVERVIEW\n")
            try:
                db_names = client.list_database_names()
                if db_name not in db_names:
                    f.write(f"Error: Database '{db_name}' not found\n")
                    print(f"Error: Database '{db_name}' not found")
                    return
            except pymongo.errors.OperationFailure:
                pass
            db = client[db_name]
            try:
                db_stats = db.command("dbStats")
                f.write(f"DATABASE: {db_name}\n")
                f.write(f"  Storage Size: {format_size(db_stats.get('storageSize', 0))}\n")
                f.write(f"  Data Size: {format_size(db_stats.get('dataSize', 0))}\n")
                f.write(f"  Collections: {db_stats.get('collections', 0)}\n")
                f.write(f"  Indexes: {db_stats.get('indexes', 0)}\n\n")
            except pymongo.errors.OperationFailure:
                f.write(f"DATABASE: {db_name}\n")
                f.write(f"  Storage Size: Unknown (Insufficient permissions)\n")
                f.write(f"  Data Size: Unknown (Insufficient permissions)\n\n")
            try:
                collection_names = db.list_collection_names()
            except pymongo.errors.OperationFailure:
                f.write("  Unable to list collections due to permissions.\n\n")
                print(f"Metadata extraction completed with limited information due to permission issues")
                return
            for coll_name in collection_names:
                collection = db[coll_name]
                try:
                    coll_stats = db.command("collStats", coll_name)
                    doc_count = coll_stats.get('count', 0)
                    storage_size = coll_stats.get('storageSize', 0)
                    avg_doc_size = coll_stats.get('avgObjSize', 0) if doc_count > 0 else 0
                    f.write(f"COLLECTION: {coll_name}\n")
                    f.write(f"  Documents: {doc_count}\n")
                    f.write(f"  Storage Size: {format_size(storage_size)}\n")
                    f.write(f"  Average Document Size: {format_size(avg_doc_size)}\n")
                except pymongo.errors.OperationFailure:
                    f.write(f"COLLECTION: {coll_name}\n")
                    f.write(f"  Stats: Unable to access (Insufficient permissions)\n")
                try:
                    indexes = list(collection.list_indexes())
                    f.write(f"  Indexes: {len(indexes)}\n")
                    for idx in indexes:
                        key_fields = ", ".join([f"{k}: {v}" for k, v in idx['key'].items()])
                        f.write(f"    - {idx.get('name')}: {key_fields}\n")
                except pymongo.errors.OperationFailure:
                    f.write(f"  Indexes: Unable to access (Insufficient permissions)\n")
                try:
                    sample_doc = collection.find_one()
                    if sample_doc:
                        field_types = detect_field_types(collection)
                        f.write("\n  FIELDS:\n")
                        for field, types in sorted(field_types.items()):
                            type_str = " or ".join(sorted(types))
                            f.write(f"    {field}: {type_str}\n")
                    else:
                        f.write("\n  No documents found\n")
                except pymongo.errors.OperationFailure:
                    f.write("\n  Unable to analyze fields (Insufficient permissions)\n")
                f.write("\n")
        print(f"Metadata successfully extracted to {output_file}")
    except Exception as e:
        print(f"Error extracting metadata: {e}")

def format_size(size_in_bytes):
    if size_in_bytes < 1024:
        return f"{size_in_bytes} bytes"
    elif size_in_bytes < 1024 * 1024:
        return f"{size_in_bytes/1024:.2f} KB"
    elif size_in_bytes < 1024 * 1024 * 1024:
        return f"{size_in_bytes/(1024*1024):.2f} MB"
    else:
        return f"{size_in_bytes/(1024*1024*1024):.2f} GB"

if __name__ == "__main__":
    mongo_uri = os.getenv("MONGODB_DATABASE_URL")
    db_name = os.getenv("DATABASE_NAME")
    output_file = "../Fine_Tuning/System_Prompt.txt"
    extract_metadata(mongo_uri,db_name,output_file)
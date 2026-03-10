#!/usr/bin/env perl
#
# hl7_segment_extractor.pl — Raw HL7 v2.x segment extraction utility
#
# Reads an HL7 v2.x message from STDIN (or a file path passed as $ARGV[0]),
# parses every segment into its constituent fields and components, and writes
# compact JSON to STDOUT.  The Python orchestration layer consumes this output
# to build typed domain objects without re-implementing the low-level HL7
# tokenisation logic in Python.
#
# USAGE
#   echo "$HL7_MSG" | perl perl/hl7_segment_extractor.pl
#   perl perl/hl7_segment_extractor.pl tests/fixtures/adt_a01.hl7
#
# OUTPUT (JSON)
#   {
#     "field_separator":     "|",
#     "component_separator": "^",
#     "repeat_separator":    "~",
#     "escape_char":         "\\",
#     "subcomp_separator":   "&",
#     "segments": [
#       {
#         "segment_id": "MSH",
#         "raw": "MSH|^~\\&|...",
#         "fields": [
#           { "raw": "MSH",    "components": ["MSH"] },
#           { "raw": "|",      "components": ["|"]   },
#           ...
#         ]
#       },
#       ...
#     ],
#     "segment_index": { "MSH": [0], "PID": [1], "PV1": [2] }
#   }
#
# EXIT CODES
#   0  success
#   1  input error (empty or missing MSH)
#   2  runtime / JSON encoding error

use strict;
use warnings;
use utf8;
use JSON ();          # cpan JSON  (or JSON::XS for speed)
use Scalar::Util qw(looks_like_number);

# ── Default HL7 v2.x delimiters (overwritten after reading MSH) ───────────────
my $FIELD_SEP     = '|';
my $COMPONENT_SEP = '^';
my $REPEAT_SEP    = '~';
my $ESCAPE_CHAR   = '\\';
my $SUBCOMP_SEP   = '&';

# ─────────────────────────────────────────────────────────────────────────────
# parse_hl7_message($raw_string) → \%result
#
# Normalises line-endings, splits on the HL7 segment terminator (CR),
# derives encoding characters from MSH-1/MSH-2, and builds the full
# segment list plus an index keyed by segment ID.
# ─────────────────────────────────────────────────────────────────────────────
sub parse_hl7_message {
    my ($raw) = @_;

    # Normalise CR LF / LF → CR  (HL7 standard terminator is \r)
    $raw =~ s/\r\n/\r/g;
    $raw =~ s/\n/\r/g;

    my @raw_segments = grep { /\S/ } split(/\r/, $raw);

    unless (@raw_segments) {
        die "INPUT_ERROR: No segments found in message\n";
    }

    # ── Validate MSH ──────────────────────────────────────────────────────────
    unless ($raw_segments[0] =~ /^MSH/) {
        die "INPUT_ERROR: First segment must be MSH, got: "
            . substr($raw_segments[0], 0, 20) . "\n";
    }

    my $msh_raw = $raw_segments[0];

    # MSH byte layout:  M S H <fs> <cs><rs><esc><sc>  ...
    #                   0 1 2  3    4   5   6    7
    $FIELD_SEP     = substr($msh_raw, 3, 1);
    $COMPONENT_SEP = substr($msh_raw, 4, 1);
    $REPEAT_SEP    = substr($msh_raw, 5, 1);
    $ESCAPE_CHAR   = substr($msh_raw, 6, 1);
    $SUBCOMP_SEP   = substr($msh_raw, 7, 1);

    my %result = (
        field_separator     => $FIELD_SEP,
        component_separator => $COMPONENT_SEP,
        repeat_separator    => $REPEAT_SEP,
        escape_char         => $ESCAPE_CHAR,
        subcomp_separator   => $SUBCOMP_SEP,
        segments            => [],
        segment_index       => {},
    );

    for my $raw_seg (@raw_segments) {
        next unless $raw_seg =~ /\S/;

        # Split on field separator (use \Q...\E to escape meta-chars)
        my @raw_fields = split(/\Q$FIELD_SEP\E/, $raw_seg, -1);
        my $seg_id     = $raw_fields[0];

        # ── MSH special case ──────────────────────────────────────────────────
        # After splitting "MSH|^~\&|...", $raw_fields[1] is the first real
        # field value.  Per the HL7 spec, MSH-1 IS the field separator and
        # MSH-2 is the encoding characters.  We insert a placeholder at
        # index 1 so that $fields[N] == MSH-N for all N ≥ 1.
        if ($seg_id eq 'MSH') {
            splice(@raw_fields, 1, 0, $FIELD_SEP);
        }

        # ── Parse components within each field ────────────────────────────────
        my @parsed_fields;
        for my $fval (@raw_fields) {
            my @components;
            if (index($fval, $COMPONENT_SEP) >= 0) {
                @components = split(/\Q$COMPONENT_SEP\E/, $fval, -1);
            } else {
                @components = ($fval);
            }
            push @parsed_fields, {
                raw        => $fval,
                components => \@components,
            };
        }

        my $segment = {
            segment_id => $seg_id,
            raw        => $raw_seg,
            fields     => \@parsed_fields,
        };

        push @{ $result{segments} }, $segment;

        # Build segment_index: segment_id → [position, ...]
        $result{segment_index}{$seg_id} //= [];
        push @{ $result{segment_index}{$seg_id} },
            scalar(@{ $result{segments} }) - 1;
    }

    return \%result;
}

# ─────────────────────────────────────────────────────────────────────────────
# main
# ─────────────────────────────────────────────────────────────────────────────
sub main {
    my $raw;

    if (@ARGV && -f $ARGV[0]) {
        # File path supplied as argument
        open(my $fh, '<:utf8', $ARGV[0])
            or die "RUNTIME_ERROR: Cannot open '$ARGV[0]': $!\n";
        local $/;
        $raw = <$fh>;
        close($fh);
    } else {
        # Read from STDIN
        binmode(STDIN, ':utf8');
        local $/;
        $raw = <STDIN>;
    }

    unless (defined $raw && $raw =~ /\S/) {
        die "INPUT_ERROR: No HL7 message data received\n";
    }

    my $parsed;
    eval { $parsed = parse_hl7_message($raw) };
    if ($@) {
        my $err = $@;
        chomp $err;
        print STDERR "$err\n";
        exit(($err =~ /^INPUT_ERROR/) ? 1 : 2);
    }

    # Encode to compact JSON (no pretty-print for pipe efficiency)
    my $json = JSON->new->utf8->canonical(0)->encode($parsed);
    binmode(STDOUT, ':utf8');
    print $json, "\n";

    exit 0;
}

main();

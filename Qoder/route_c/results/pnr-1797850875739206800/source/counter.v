`timescale 1ns/1ps
`default_nettype none
// Shadow of accepted BLAB1 records. Do not use object ID as a predictor: it can memorize the sample.
// For each subset of {class, context, condition}, disprove determinism with two different
// objects agreeing on that subset but explicitly differing in outcome at a fixed time.
module counter(input wire clk,rst,start,input wire [7:0] cmd,input wire [87:0] packet,
               output reg done,output reg [127:0] result);
 reg [87:0] bank[0:31];reg [5:0] count,i,j;reg [87:0] a,b,q;
 reg [2:0] step,term;
 reg [7:0] comparable,refuted,crossgroup;
 reg [69:0] witness;
 reg [9:0] shift_pair;
 wire [2:0] shared;
 genvar k;
 generate for(k=0;k<3;k=k+1)begin:field
  assign shared[k]=a[24+8*k+:8]!=0&&a[24+8*k+:8]==b[24+8*k+:8];
 end endgenerate
 wire same_scope=(a[15:0]==q[15:0])&&(b[15:0]==q[15:0])&&(a[55:48]==q[55:48])&&(b[55:48]==q[55:48])&&a[63:56]<=q[63:56]&&b[63:56]<=q[63:56];
 wire changed=a[87:80]!=b[87:80];
 wire independent_source=a[71:64]!=b[71:64];
 wire accept=packet[7:0]!=0&&packet[15:8]!=0&&packet[23:16]!=0&&packet[55:48]!=0&&packet[63:56]!=0&&packet[71:64]!=0&&packet[79:72]==1&&packet[87:80]>=1&&packet[87:80]<=3;
 localparam IDLE=0,GET=1,COMPARE=2,ADVANCE=3,SEND=4;
 always @(posedge clk)begin
  done<=0;
  if(rst)begin count<=0;step<=IDLE;result<=0;end
  else case(step)
   IDLE:if(start)begin
    if(cmd==1)count<=0;
    if(cmd==2&&count<32&&accept)begin bank[count[4:0]]<=packet;count<=count+1'b1;end
    if(cmd==5)begin
     if(packet[47:16]!=0||packet[87:64]!=0||packet[7:0]==0||packet[15:8]==0||packet[55:48]==0||packet[63:56]==0)begin result<=128'hff;done<=1;end
     else begin q<=packet;i<=0;j<=1;witness<=0;refuted<=0;comparable<=0;crossgroup<=0;shift_pair<=0;step<=GET;end
    end
   end
   GET:if(j>=count)step<=SEND;
       else begin a<=bank[i[4:0]];b<=bank[j[4:0]];term<=1;step<=COMPARE;end
   COMPARE:begin
    // A same-object change across epochs must NEVER be used as within-epoch opposite evidence.
    if(a[15:0]==q[15:0]&&b[15:0]==q[15:0]&&a[63:56]<=q[63:56]&&b[63:56]<=q[63:56]&&
       a[47:16]==b[47:16]&&shared==7&&a[55:48]!=b[55:48]&&(a[55:48]==q[55:48]||b[55:48]==q[55:48])&&changed&&shift_pair==0)
       shift_pair<={j[4:0],i[4:0]};
    if(same_scope&&a[23:16]!=b[23:16]&&(term&shared)==term)begin
     comparable[term]<=1;
     if(changed)begin
      if(!refuted[term]||(!crossgroup[term]&&independent_source))witness[(term-1)*10+:10]<={j[4:0],i[4:0]};
      refuted[term]<=1;
      if(independent_source)crossgroup[term]<=1;
     end
    end
    if(term==7)step<=ADVANCE;else term<=term+1'b1;
   end
   ADVANCE:begin
    if(j+1'b1<count)j<=j+1'b1;
    else begin i<=i+1'b1;j<=i+2;end
    step<=GET;
   end
   SEND:begin result<={10'b0,count,shift_pair,witness,crossgroup,refuted,comparable,8'hc2};done<=1;step<=IDLE;end
   default:step<=IDLE;
  endcase
 end
endmodule
`default_nettype wire
